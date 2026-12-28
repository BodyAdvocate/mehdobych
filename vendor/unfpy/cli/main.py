"""CLI entry point for unfpy petroleum engineering calculations."""

import click

from unfpy.cli.docs_command import docs
from unfpy.cli.esp_commands import esp_head, esp_power, well_esp_calc
from unfpy.cli.flow_commands import mf_gradient
from unfpy.cli.pvt_commands import pvt, pvt_pb, pvt_rs, pvt_z
from unfpy.cli.util_commands import hydrate, hydrate_temp, ipr, pipe, units_convert, zfactor


@click.group()
@click.version_option('0.2.0', prog_name='unfpy')
def cli():
    """unfpy — petroleum engineering calculations."""
    pass


cli.add_command(pvt)
cli.add_command(pvt_pb)
cli.add_command(pvt_rs)
cli.add_command(pvt_z)
cli.add_command(mf_gradient)
cli.add_command(esp_head)
cli.add_command(esp_power)
cli.add_command(well_esp_calc)
cli.add_command(pipe)
cli.add_command(zfactor)
cli.add_command(ipr)
cli.add_command(hydrate)
cli.add_command(units_convert)
cli.add_command(hydrate_temp)
cli.add_command(docs)
