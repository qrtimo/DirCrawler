import sys
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

class DisplayManager:
    def __init__(self, quiet_mode=False):
        self.console = Console()
        self.quiet_mode = quiet_mode

    # =====================================================================
    # LOGGING (No spinners, just clean, professional status updates)
    # =====================================================================
    def log_info(self, message):
        if not self.quiet_mode:
            self.console.print(f"[bold blue][*][/bold blue] {message}")

    def log_success(self, message):
        if not self.quiet_mode:
            self.console.print(f"[bold green][+][/bold green] {message}")

    def log_warning(self, message):
        if not self.quiet_mode:
            self.console.print(f"[bold yellow][!][/bold yellow] {message}")

    def log_error(self, message):
        # Errors always print, even in quiet mode, to stderr
        self.console.print(f"[bold red][-][/bold red] {message}", style="bold red")

    def log_phase(self, phase_num, title):
        if not self.quiet_mode:
            self.console.print(f"\n[bold cyan]─── Phase {phase_num}: {title} ───[/bold cyan]")

    # =====================================================================
    # STARTUP CONFIGURATION BOX
    # =====================================================================
    def print_startup_box(self, target, config, proxy_status, scope):
        if self.quiet_mode:
            return

        # Build the configuration text
        config_text = (
            f"[bold]Target:[/bold]   {target}\n"
            f"[bold]Depth:[/bold]    {config['general']['max_depth']}\n"
            f"[bold]Scope:[/bold]    {scope}\n"
            f"[bold]Proxies:[/bold]  {proxy_status}\n"
            f"[bold]Threads:[/bold]  {config['general']['concurrent_threads']}\n"
            f"[bold]Stealth:[/bold]  {config['stealth']['delay_min']}s - {config['stealth']['delay_max']}s delay"
        )

        # Create a clean, colored panel
        panel = Panel(
            config_text,
            title="[bold white]DirCrawler // Professional Engine[/bold white]",
            subtitle="[dim]Initializing stealth modules...[/dim]",
            border_style="bright_cyan",
            box=box.ROUNDED,
            padding=(1, 2)
        )
        
        self.console.print(panel)
        self.console.print() # Add a blank line for breathing room

    # =====================================================================
    # RESULTS TABLE
    # =====================================================================
    def print_results_table(self, results):
        """
        Expects results to be a list of dicts: 
        [{'source': 'JS', 'type': 'DIR', 'status': '200', 'url': '/admin/'}, ...]
        """
        if self.quiet_mode:
            # In quiet mode, just dump raw URLs for piping to other tools
            for res in results:
                print(res['url'])
            return

        if not results:
            self.log_warning("No valid endpoints or directories found.")
            return

        # Create the Rich Table
        table = Table(
            title=f"[bold green]Verified Endpoints & Directories ({len(results)} found)[/bold green]",
            box=box.SIMPLE_HEAVY,
            header_style="bold magenta",
            show_lines=False
        )

        # Add columns
        table.add_column("Source", justify="center", style="cyan", width=8)
        table.add_column("Type", justify="center", style="yellow", width=8)
        table.add_column("Status", justify="center", style="bold", width=8)
        table.add_column("Endpoint / Directory", style="white", ratio=1)

        # Populate rows
        for res in results:
            # Color code the status
            status = res['status']
            if status.startswith('2'):
                status_style = "bold green"
            elif status.startswith('3'):
                status_style = "bold blue"
            elif status.startswith('4'):
                status_style = "bold yellow"
            elif status.startswith('5'):
                status_style = "bold red"
            else:
                status_style = "dim"

            table.add_row(
                res['source'],
                res['type'],
                Text(status, style=status_style),
                res['url']
            )

        self.console.print()
        self.console.print(table)
        self.console.print()

    # =====================================================================
    # EXPORTER FEEDBACK
    # =====================================================================
    def log_export(self, filepath, count):
        if not self.quiet_mode:
            self.console.print(f"[bold green][✓][/bold green] Results successfully exported to: [bold cyan]{filepath}[/bold cyan] ({count} entries)")
