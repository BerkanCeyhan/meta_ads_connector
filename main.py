#!/usr/bin/env python3
"""
Meta Ads Connector CLI
Automatisiert das Erstellen und Verwalten von Meta-Kampagnen.
"""

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box
from rich.text import Text

app = typer.Typer(
    name="meta-ads",
    help="Meta Ads Connector — Kampagnen via YAML automatisch hochladen und verwalten.",
    no_args_is_help=True,
)
db_app = typer.Typer(help="Datenbank-Verwaltung.")
app.add_typer(db_app, name="db")

console = Console()


def _init() -> tuple:
    """Initialisiert DB, API und gibt (account, repo, session) zurück."""
    from db.database import init_db, get_session
    from db.repository import CampaignRepository
    from meta_ads.auth import initialize_api

    init_db()
    account = initialize_api()
    return account


def _get_repo_and_session():
    from db.database import get_session
    from db.repository import CampaignRepository
    session_ctx = get_session()
    session = session_ctx.__enter__()
    repo = CampaignRepository(session)
    return repo, session, session_ctx


# ─────────────────────────────────────────────────────────────────
# UPLOAD
# ─────────────────────────────────────────────────────────────────


@app.command()
def upload(
    yaml_file: Annotated[Optional[Path], typer.Argument(help="Pfad zur YAML-Kampagnendatei")] = None,
    directory: Annotated[Optional[Path], typer.Option("--dir", "-d", help="Alle YAMLs in diesem Ordner hochladen")] = None,
    dry_run: bool = False,
    verbose: bool = False,
):
    """Lädt eine oder mehrere YAML-Kampagnendateien zu Meta Ads hoch."""
    from utils.logger import configure_logging
    configure_logging("DEBUG" if verbose else "INFO")

    if not yaml_file and not directory:
        console.print("[red]Fehler:[/red] YAML-Datei oder --dir muss angegeben werden.")
        raise typer.Exit(1)

    yaml_files = []
    if yaml_file:
        yaml_files = [yaml_file]
    elif directory:
        if not directory.exists():
            console.print(f"[red]Fehler:[/red] Verzeichnis nicht gefunden: {directory}")
            raise typer.Exit(1)
        yaml_files = list(directory.glob("*.yaml")) + list(directory.glob("*.yml"))
        if not yaml_files:
            console.print(f"[yellow]Keine YAML-Dateien in {directory} gefunden.[/yellow]")
            raise typer.Exit(0)

    for yaml_path in yaml_files:
        console.print(f"\n[bold]Verarbeite:[/bold] {yaml_path.name}")
        _upload_single(yaml_path, dry_run=dry_run)


def _upload_single(yaml_path: Path, dry_run: bool = False) -> None:
    """Verarbeitet eine einzelne YAML-Datei."""
    from meta_ads.validator import dry_run as run_dry_run, load_yaml, validate_yaml, validate_assets
    from meta_ads.uploader import upload_campaign
    from meta_ads.exceptions import ValidationError, MetaAdsError

    # Dry-run (Validierung)
    result = run_dry_run(yaml_path)
    _print_validation_result(result, yaml_path)

    if not result["valid"]:
        raise typer.Exit(1)

    if dry_run:
        console.print("\n[green]✓ Dry-run erfolgreich — kein Upload durchgeführt.[/green]")
        return

    # Echter Upload
    console.print("\n[bold blue]Starte Upload...[/bold blue]")
    try:
        account = _init()
        repo, session, session_ctx = _get_repo_and_session()
        try:
            data = load_yaml(yaml_path)
            definition = validate_yaml(data)
            upload_result = upload_campaign(
                definition=definition,
                account=account,
                repo=repo,
                yaml_path=str(yaml_path),
                base_dir=Path.cwd(),
            )
            session_ctx.__exit__(None, None, None)
            _print_upload_result(upload_result, definition.campaign.name)
        except Exception as e:
            session_ctx.__exit__(type(e), e, e.__traceback__)
            raise

    except ValidationError as e:
        console.print(f"\n[red]Validierungsfehler:[/red]")
        for err in e.errors:
            console.print(f"  • {err}")
        raise typer.Exit(1)
    except MetaAdsError as e:
        console.print(f"\n[red]API-Fehler:[/red] {e}")
        raise typer.Exit(2)


def _print_validation_result(result: dict, yaml_path: Path) -> None:
    """Gibt das Validierungsergebnis formatiert aus."""
    summary = result.get("summary", {})

    if result["valid"]:
        status = "[green]✓ VALID[/green]"
    else:
        status = "[red]✗ INVALID[/red]"

    console.print(f"\nValidierung: {status}")

    if summary:
        table = Table(box=box.SIMPLE, show_header=False, padding=(0, 1))
        table.add_column("Feld", style="dim")
        table.add_column("Wert")
        table.add_row("Kampagne", summary.get("campaign_name", ""))
        table.add_row("Objective", summary.get("objective", ""))
        table.add_row("Status", summary.get("status", ""))
        budget = summary.get("budget", {})
        table.add_row("Budget", f"{budget.get('type', '')} — {budget.get('amount', '')} €")
        table.add_row("Ad Sets", str(summary.get("ad_sets", 0)))
        table.add_row("Ads gesamt", str(summary.get("total_ads", 0)))
        table.add_row("  davon Bilder", str(summary.get("image_ads", 0)))
        table.add_row("  davon Videos", str(summary.get("video_ads", 0)))
        console.print(table)

    if result["errors"]:
        console.print("\n[red]Fehler:[/red]")
        for err in result["errors"]:
            console.print(f"  [red]✗[/red] {err}")

    if result["warnings"]:
        console.print("\n[yellow]Warnungen:[/yellow]")
        for warn in result["warnings"]:
            console.print(f"  [yellow]![/yellow] {warn}")


def _print_upload_result(result: dict, campaign_name: str) -> None:
    """Gibt das Upload-Ergebnis als Tabelle aus."""
    console.print(
        Panel(
            f"[bold green]✓ Kampagne erfolgreich hochgeladen![/bold green]\n"
            f"Name: {campaign_name}",
            border_style="green",
        )
    )

    table = Table(title="Erstellte Ressourcen", box=box.ROUNDED)
    table.add_column("Typ", style="bold")
    table.add_column("ID", style="cyan")

    table.add_row("Kampagne", result["campaign_id"])
    for ad_set_id in result["ad_set_ids"]:
        table.add_row("Ad Set", ad_set_id)
    for ad_id in result["ad_ids"]:
        table.add_row("Ad", ad_id)

    console.print(table)


# ─────────────────────────────────────────────────────────────────
# VALIDATE
# ─────────────────────────────────────────────────────────────────


@app.command()
def validate(
    yaml_file: Annotated[Path, typer.Argument(help="Pfad zur YAML-Kampagnendatei")],
):
    """Validiert eine YAML-Kampagnendatei ohne Upload."""
    from meta_ads.validator import dry_run

    if not yaml_file.exists():
        console.print(f"[red]Fehler:[/red] Datei nicht gefunden: {yaml_file}")
        raise typer.Exit(1)

    result = dry_run(yaml_file)
    _print_validation_result(result, yaml_file)

    if result["valid"]:
        console.print("\n[green]✓ Kampagne ist bereit für den Upload.[/green]")
    else:
        raise typer.Exit(1)


# ─────────────────────────────────────────────────────────────────
# STATUS
# ─────────────────────────────────────────────────────────────────


@app.command()
def status(
    campaign_id: Optional[str] = typer.Option(None, "--campaign-id", help="Einzelne Kampagnen-ID"),
    output_format: str = typer.Option("table", "--format", help="Ausgabeformat: table | json"),
):
    """Zeigt den Live-Status getrackte Kampagnen aus der Meta API."""
    from meta_ads.status_checker import get_campaign_status, get_all_tracked_statuses
    from meta_ads.exceptions import MetaAdsError
    import json

    _init()
    repo, session, session_ctx = _get_repo_and_session()

    try:
        if campaign_id:
            statuses = [get_campaign_status(campaign_id)]
        else:
            all_ids = repo.get_all_campaign_meta_ids()
            if not all_ids:
                console.print("[yellow]Keine getrackte Kampagnen gefunden.[/yellow]")
                console.print("Tipp: Kampagnen mit [bold]python main.py upload[/bold] hochladen.")
                return
            console.print(f"Lade Status für {len(all_ids)} Kampagne(n)...")
            statuses = get_all_tracked_statuses(all_ids)

        session_ctx.__exit__(None, None, None)

        if output_format == "json":
            console.print_json(json.dumps(statuses, ensure_ascii=False))
            return

        _print_status_table(statuses)

    except MetaAdsError as e:
        session_ctx.__exit__(type(e), e, e.__traceback__)
        console.print(f"[red]Fehler:[/red] {e}")
        raise typer.Exit(2)


def _print_status_table(statuses: list[dict]) -> None:
    """Gibt Status-Daten als Rich-Tabelle aus."""
    table = Table(
        title="Kampagnen-Status",
        box=box.ROUNDED,
        show_lines=True,
    )
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Name", max_width=35)
    table.add_column("Status")
    table.add_column("Objective", max_width=20)
    table.add_column("Budget/Tag")

    for s in statuses:
        eff_status = s.get("effective_status", s.get("status", "?"))
        status_color = {
            "ACTIVE": "green",
            "PAUSED": "yellow",
            "DELETED": "red",
            "ARCHIVED": "dim",
            "NOT_FOUND": "red",
            "ERROR": "red",
        }.get(eff_status, "white")

        budget = ""
        if s.get("daily_budget_eur") is not None:
            budget = f"{s['daily_budget_eur']:.2f} €/Tag"
        elif s.get("daily_budget"):
            budget = f"{int(s['daily_budget']) / 100:.2f} €/Tag"

        table.add_row(
            s.get("id", "?"),
            s.get("name", "?"),
            f"[{status_color}]{eff_status}[/{status_color}]",
            s.get("objective", ""),
            budget,
        )

    console.print(table)


# ─────────────────────────────────────────────────────────────────
# PAUSE / ACTIVATE
# ─────────────────────────────────────────────────────────────────


@app.command()
def pause(
    campaign_id: Optional[str] = typer.Option(None, "--campaign-id", help="Kampagnen-ID"),
    adset_id: Optional[str] = typer.Option(None, "--adset-id", help="Ad Set-ID"),
):
    """Pausiert eine Kampagne oder ein Ad Set."""
    from meta_ads.campaign_manager import pause_campaign
    from meta_ads.adset_manager import pause_adset

    _init()

    if campaign_id:
        pause_campaign(campaign_id)
        console.print(f"[green]✓ Kampagne {campaign_id} pausiert.[/green]")
    elif adset_id:
        pause_adset(adset_id)
        console.print(f"[green]✓ Ad Set {adset_id} pausiert.[/green]")
    else:
        console.print("[red]Fehler:[/red] --campaign-id oder --adset-id muss angegeben werden.")
        raise typer.Exit(1)


@app.command()
def activate(
    campaign_id: Optional[str] = typer.Option(None, "--campaign-id", help="Kampagnen-ID"),
    adset_id: Optional[str] = typer.Option(None, "--adset-id", help="Ad Set-ID"),
):
    """Aktiviert eine Kampagne oder ein Ad Set."""
    from meta_ads.campaign_manager import activate_campaign
    from meta_ads.adset_manager import activate_adset

    _init()

    if campaign_id:
        activate_campaign(campaign_id)
        console.print(f"[green]✓ Kampagne {campaign_id} aktiviert.[/green]")
    elif adset_id:
        activate_adset(adset_id)
        console.print(f"[green]✓ Ad Set {adset_id} aktiviert.[/green]")
    else:
        console.print("[red]Fehler:[/red] --campaign-id oder --adset-id muss angegeben werden.")
        raise typer.Exit(1)


# ─────────────────────────────────────────────────────────────────
# SET-BUDGET
# ─────────────────────────────────────────────────────────────────


@app.command(name="set-budget")
def set_budget(
    campaign_id: str = typer.Option(..., "--campaign-id", help="Kampagnen-ID"),
    daily: Optional[int] = typer.Option(None, "--daily", help="Tagesbudget in Cent (z.B. 5000 = 50,00 €)"),
    lifetime: Optional[int] = typer.Option(None, "--lifetime", help="Gesamtbudget in Cent"),
):
    """Ändert das Budget einer bestehenden Kampagne."""
    from meta_ads.campaign_manager import update_campaign_budget

    if not daily and not lifetime:
        console.print("[red]Fehler:[/red] --daily oder --lifetime muss angegeben werden.")
        raise typer.Exit(1)

    _init()
    update_campaign_budget(campaign_id, daily_budget=daily, lifetime_budget=lifetime)

    if daily:
        console.print(f"[green]✓ Tagesbudget auf {daily / 100:.2f} € gesetzt.[/green]")
    if lifetime:
        console.print(f"[green]✓ Gesamtbudget auf {lifetime / 100:.2f} € gesetzt.[/green]")


# ─────────────────────────────────────────────────────────────────
# DUPLICATE
# ─────────────────────────────────────────────────────────────────


@app.command()
def duplicate(
    campaign_id: str = typer.Option(..., "--campaign-id", help="Quell-Kampagnen-ID"),
    name: Optional[str] = typer.Option(None, "--name", help="Name der neuen Kampagne"),
    budget: Optional[int] = typer.Option(None, "--budget", help="Neues Tagesbudget in Cent"),
    new_status: Optional[str] = typer.Option(None, "--status", help="Status: ACTIVE | PAUSED"),
):
    """Dupliziert eine bestehende Kampagne mit optionalen Overrides."""
    from meta_ads.duplicator import duplicate_campaign
    from meta_ads.exceptions import DuplicationError

    account = _init()
    repo, session, session_ctx = _get_repo_and_session()

    try:
        new_id = duplicate_campaign(
            source_campaign_id=campaign_id,
            account=account,
            repo=repo,
            new_name=name,
            new_daily_budget=budget,
            new_status=new_status,
        )
        session_ctx.__exit__(None, None, None)
        console.print(
            Panel(
                f"[bold green]✓ Kampagne dupliziert![/bold green]\n"
                f"Neue Kampagnen-ID: [cyan]{new_id}[/cyan]",
                border_style="green",
            )
        )
    except DuplicationError as e:
        session_ctx.__exit__(type(e), e, e.__traceback__)
        console.print(f"[red]Fehler beim Duplizieren:[/red] {e}")
        raise typer.Exit(2)


# ─────────────────────────────────────────────────────────────────
# SERVE (Web-Dashboard)
# ─────────────────────────────────────────────────────────────────


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Host-Adresse"),
    port: int = typer.Option(8000, "--port", help="Port"),
):
    """Startet das lokale Web-Dashboard."""
    import uvicorn
    from web.app import create_app

    console.print(
        Panel(
            f"[bold]Meta Ads Dashboard[/bold]\n"
            f"Öffne: [link]http://{host}:{port}[/link]",
            border_style="blue",
        )
    )

    from db.database import init_db
    init_db()

    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


# ─────────────────────────────────────────────────────────────────
# DB COMMANDS
# ─────────────────────────────────────────────────────────────────


@db_app.command("init")
def db_init():
    """Initialisiert die SQLite-Datenbank und erstellt alle Tabellen."""
    from db.database import init_db
    init_db()
    console.print("[green]✓ Datenbank initialisiert.[/green]")


@db_app.command("list")
def db_list():
    """Listet alle getrackte Kampagnen aus der lokalen Datenbank."""
    from db.database import init_db, get_session
    from db.repository import CampaignRepository

    init_db()
    with get_session() as session:
        repo = CampaignRepository(session)
        campaigns = repo.get_all_campaigns()

    if not campaigns:
        console.print("[yellow]Keine Kampagnen in der Datenbank.[/yellow]")
        return

    table = Table(title="Lokale Kampagnen-Datenbank", box=box.ROUNDED)
    table.add_column("Meta ID", style="cyan")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Erstellt")
    table.add_column("YAML")

    for c in campaigns:
        table.add_row(
            c.meta_campaign_id,
            c.name,
            c.status or "?",
            c.created_at.strftime("%Y-%m-%d %H:%M") if c.created_at else "",
            Path(c.yaml_path).name if c.yaml_path else "",
        )

    console.print(table)


@db_app.command("clear")
def db_clear(
    yes: bool = False,
):
    """Löscht alle lokalen Tracking-Daten (NICHT die Kampagnen bei Meta!)."""
    if not yes:
        confirmed = typer.confirm(
            "Alle lokalen Tracking-Daten löschen? "
            "(Kampagnen bei Meta bleiben erhalten)"
        )
        if not confirmed:
            console.print("Abgebrochen.")
            return

    from db.database import init_db, get_engine
    from db.models import Base

    init_db()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    console.print("[green]✓ Lokale Daten gelöscht.[/green]")


# ─────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app()
