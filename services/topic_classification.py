"""Topic classification, multi-topic detection and topic matching
(V2 Features 6, 7 and 11).

The keyword that surfaced a channel is a statement about YouTube's search
ranking, not about what the creator teaches -- a channel can rank for "UPSC"
while actually publishing generic motivational content. V2 therefore reads
the creator's own recent video titles and descriptions and decides what they
*actually* publish.

Classification is lexicon-based and fully deterministic:

* it needs no model, no API key and no network call, so it cannot fail a
  discovery run or add latency;
* identical input always yields an identical result, which makes it testable
  and makes stored topics reproducible;
* the taxonomy lives in ``config/discovery/topics.json``, so topics are
  retuned by editing data (Feature 13), not code.

Video text is weighted above channel text, because a channel description is
marketing copy written once while the video feed is what the creator is
actually doing now.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config.settings import Settings
from services.discovery_config import DiscoveryConfigLoader
from utils.logging import get_logger

logger = get_logger(__name__)

# A strong term is unambiguous ("upsc", "jee advanced"); an ordinary term is
# merely suggestive ("physics", "career"). Weighting them differently stops a
# single generic word from outvoting a decisive one.
_STRONG_TERM_WEIGHT = 3.0
_ORDINARY_TERM_WEIGHT = 1.0

# Video text is the primary evidence; channel metadata only corroborates.
_VIDEO_TEXT_WEIGHT = 1.0
_CHANNEL_TEXT_WEIGHT = 0.5


@dataclass(frozen=True)
class TopicClassification:
    primary_topic: str | None
    secondary_topic: str | None
    topic_confidence: float | None
    all_topics: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "primary_topic": self.primary_topic,
            "secondary_topic": self.secondary_topic,
            "topic_confidence": self.topic_confidence,
            # Stored as a comma-separated string to stay portable across the
            # existing Text columns rather than introducing a JSON column and
            # a migration-time type dependency.
            "all_topics": ", ".join(self.all_topics) if self.all_topics else None,
        }

    def confidence_for(self, topic_label: str) -> float:
        """Confidence that this creator covers ``topic_label`` (0.0-1.0).

        Matches on either the taxonomy label or the topic id, case-insensitively,
        so ``DESIRED_TOPIC`` can be set to "Online MBA", "mba" or "MBA".
        """
        needle = topic_label.strip().casefold()
        if not needle:
            return 0.0
        for label, score in self.scores.items():
            if label.casefold() == needle:
                return score
        return 0.0


class TopicClassificationService:
    def __init__(
        self,
        settings: Settings,
        config_loader: DiscoveryConfigLoader | None = None,
    ) -> None:
        self._settings = settings
        self._config_loader = config_loader or DiscoveryConfigLoader(settings)
        self._taxonomy: dict[str, Any] | None = None
        self._pattern_cache: dict[str, re.Pattern[str]] = {}

    def classify(
        self,
        videos: list[dict[str, Any]],
        *,
        channel_title: str | None = None,
        channel_description: str | None = None,
    ) -> TopicClassification:
        if not self._settings.v2_topic_classification_active:
            return TopicClassification(None, None, None)

        taxonomy = self._load_taxonomy()
        if not taxonomy:
            return TopicClassification(None, None, None)

        video_text = self._video_text(videos)
        channel_text = " ".join(part for part in (channel_title, channel_description) if part)

        raw_scores: dict[str, float] = {}
        id_to_label: dict[str, str] = {}
        for topic_id, definition in taxonomy.items():
            if not isinstance(definition, dict):
                continue
            label = str(definition.get("label") or topic_id)
            id_to_label[topic_id] = label
            score = (
                self._score_text(video_text, definition) * _VIDEO_TEXT_WEIGHT
                + self._score_text(channel_text, definition) * _CHANNEL_TEXT_WEIGHT
            )
            weight = float(definition.get("weight", 1.0) or 1.0)
            raw_scores[label] = score * weight


        total = sum(raw_scores.values())
        if total <= 0:
            return TopicClassification(None, None, None)

        # Confidence is each topic's share of all topical evidence found, so
        # a creator split evenly across two domains reads as ~0.5/0.5 rather
        # than two independent "high confidence" claims.
        confidences = {
            label: round(score / total, 4)
            for label, score in raw_scores.items()
            if score > 0
        }
        ranked = sorted(confidences.items(), key=lambda item: item[1], reverse=True)

        settings = self._settings
        all_topics = [
            label
            for label, confidence in ranked
            if confidence >= settings.topic_min_confidence
        ][: max(settings.topic_max_topics, 1)]

        primary_label, primary_confidence = ranked[0]
        secondary_label = None
        if len(ranked) > 1 and ranked[1][1] >= settings.topic_secondary_min_confidence:
            secondary_label = ranked[1][0]

        classification = TopicClassification(
            primary_topic=primary_label,
            secondary_topic=secondary_label,
            topic_confidence=primary_confidence,
            all_topics=all_topics,
            scores=confidences,
        )
        logger.info(
            "Creator topics classified",
            primary_topic=primary_label,
            secondary_topic=secondary_label,
            confidence=primary_confidence,
            all_topics=all_topics,
        )
        return classification

    def topic_match_score(
        self, classification: TopicClassification, desired_topic: str | None = None
    ) -> float | None:
        """0-100 score for how well a creator matches the operator's desired
        topic (Feature 11).

        Returns ``None`` when no desired topic is configured -- that is
        "not applicable", and callers must not treat it as a zero, or every
        creator would be penalised whenever targeting is switched off.
        """
        target = desired_topic if desired_topic is not None else self._settings.desired_topic
        if not target or not target.strip():
            return None
        return round(classification.confidence_for(target) * 100, 2)

    def _load_taxonomy(self) -> dict[str, Any]:
        if self._taxonomy is None:
            self._taxonomy = self._config_loader.topic_taxonomy()
        return self._taxonomy

    def _video_text(self, videos: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for video in videos:
            title = video.get("title")
            description = video.get("description")
            if title:
                parts.append(str(title))
            if description:
                # Only the head of a description is signal; the tail is
                # boilerplate links, hashtags and affiliate blocks that would
                # otherwise dominate the term counts.
                parts.append(str(description)[:500])
        return " ".join(parts)

    def _score_text(self, text: str, definition: dict[str, Any]) -> float:
        if not text:
            return 0.0
        haystack = text.casefold()
        score = 0.0
        for term in definition.get("strong_terms", []) or []:
            score += self._count_term(haystack, term) * _STRONG_TERM_WEIGHT
        for term in definition.get("terms", []) or []:
            score += self._count_term(haystack, term) * _ORDINARY_TERM_WEIGHT
        return score

    def _count_term(self, haystack: str, term: Any) -> int:
        if not isinstance(term, str) or not term.strip():
            return 0
        pattern = self._pattern_for(term.strip().casefold())
        return len(pattern.findall(haystack))

    def _pattern_for(self, term: str) -> re.Pattern[str]:
        """Whole-word matching so "ias" does not match "bias" and "cat" does
        not match "education". Patterns are compiled once and cached: a
        discovery sweep classifies hundreds of channels against the same
        taxonomy."""
        cached = self._pattern_cache.get(term)
        if cached is None:
            cached = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)")
            self._pattern_cache[term] = cached
        return cached
