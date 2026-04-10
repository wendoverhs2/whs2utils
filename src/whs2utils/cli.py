import click
from . import noiserun
from . import noisegoalseek

@click.group()
def cli():
    """whs2utils: A utility CLI for various tasks."""
    pass

@cli.command()
def makenoise():
    """
    Stub click command

    Example: whs2utils noiserun
    """
    print('Welcome to whs2utils noiserun')

    noiserun.run()

@cli.command()
@click.option("--target", type=float, default=57.5, show_default=True,
              help="Target LaMAX in dB to solve for.")
@click.option("--lo", type=float, default=100.0, show_default=True,
              help="Lower bound of train speed search bracket (kph).")
@click.option("--hi", type=float, default=400.0, show_default=True,
              help="Upper bound of train speed search bracket (kph).")
def goalseek(target, lo, hi):
    """
    Goal-seek the train speed (kph) that yields a target LaMAX for each
    unique (param-signature, receptor) combination. Param sets that differ
    only in kph are deduplicated.
    """
    print(f"Goal-seek for LaMAX={target} dB, kph in [{lo}, {hi}]")
    noisegoalseek.run_goalseek(target=target, lo=lo, hi=hi)

if __name__ == "__main__":
    cli()
