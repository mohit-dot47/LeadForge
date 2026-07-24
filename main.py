import argparse

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel

from collectors.manager import CollectorManager
from config.loader import ConfigLoader
from core.logger import setup_logger

from enrichment.enrichment_manager import EnrichmentManager
from export.csv_export import CSVExporter
from scoring.lead_filter import LeadFilter

load_dotenv()  # picks up FOURSQUARE_API_KEY / GOOGLE_PLACES_API_KEY from .env

console = Console()


def banner():
    console.print(
        Panel.fit(
            "[bold cyan]LeadForge[/bold cyan]\n"
            "[green]Version 0.6.0[/green]",
            title="Lead Generation Engine",
        )
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--client", required=True)
    parser.add_argument("--industry", required=True)
    parser.add_argument("--city", required=True)
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Max leads to enrich (each one costs a Places API call + website "
             "fetch). Raise this once you've confirmed Places is working -- "
             "just watch your free-tier usage as you go up.",
    )

    args = parser.parse_args()

    logger = setup_logger()

    banner()

    loader = ConfigLoader()

    client = loader.load_client(args.client)

    console.print(f"[green]Client[/green]: {client['name']}")
    console.print(f"[green]Industry[/green]: {args.industry}")
    console.print(f"[green]City[/green]: {args.city}")

    manager = CollectorManager()

    console.print("\n[cyan]Collecting Leads...[/cyan]")

    leads = manager.search(
        args.industry,
        args.city,
    )

    total_collected = len(leads)

    console.print(
        f"[green]Collected[/green]: {total_collected} leads"
    )

    if not leads:
        console.print("[red]No leads found.[/red]")
        return

    # ---------------------------------------------------
    # Lead Qualification
    # ---------------------------------------------------

    console.print("\n[cyan]Filtering Leads...[/cyan]")

    lead_filter = LeadFilter(remove_chains=client.get("reject_chains", True))

    qualified, stats = lead_filter.filter_with_stats(
        leads, industry=args.industry
    )

    lead_filter.print_stats(stats)

    console.print(
        f"[green]Qualified[/green]: {len(qualified)} leads"
    )

    if not qualified:
        console.print(
            "[red]No qualified leads after filtering.[/red]"
        )
        return

    # ---------------------------------------------------
    # Enrichment
    # ---------------------------------------------------

    console.print("\n[cyan]Enriching Leads...[/cyan]")

    enricher = EnrichmentManager()

    enriched = enricher.enrich(
        qualified[:args.limit]
    )

    console.print(
        f"[green]Enriched[/green]: {len(enriched)} leads"
    )

    # ---------------------------------------------------
    # Export
    # ---------------------------------------------------

    console.print("\n[cyan]Exporting CSV...[/cyan]")

    exporter = CSVExporter()

    filename = (
        f"{args.industry}_{args.city}"
        .replace(" ", "_")
        .lower()
    )

    output = exporter.export(
        enriched,
        filename,
    )

    console.print()

    console.print(
        f"[bold green]CSV Saved[/bold green]"
    )

    console.print(output)

    console.print()

    console.print(
        "[bold cyan]Pipeline Summary[/bold cyan]"
    )

    console.print(
        f"Collected : {total_collected}"
    )

    console.print(
        f"Qualified : {len(qualified)}"
    )

    console.print(
        f"Enriched  : {len(enriched)}"
    )

    logger.info("LeadForge Pipeline Finished Successfully")


if __name__ == "__main__":
    main()