import csv
import io

from models.creator import Creator


class CsvExportService:
    columns = [
        "username",
        "profile_url",
        "followers",
        "following",
        "posts",
        "bio",
        "category",
        "city",
        "state",
        "country",
        "email",
        "website",
        "verified",
        "business_account",
        "language",
        "last_scraped",
    ]

    def export(self, creators: list[Creator]) -> str:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=self.columns)
        writer.writeheader()
        for creator in creators:
            writer.writerow({column: getattr(creator, column) for column in self.columns})
        return output.getvalue()
