from pathlib import Path
import pandas as pd


class CSVExporter:

    def __init__(self):
        self.output_dir = Path("output")
        self.output_dir.mkdir(exist_ok=True)

    def export(self, leads, filename):

        df = pd.DataFrame(leads)

        path = self.output_dir / f"{filename}.csv"

        df.to_csv(path, index=False)

        return path