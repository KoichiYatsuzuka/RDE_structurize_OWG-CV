# %%
"""Save the processed OWG spectra of each CV loop as CSV files and figures.

The file names and the figure are those of codes/scripts/python_codes.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Final

import ABCD.UV_vis.SIS_OWG as sis
from matplotlib import rc_context
from matplotlib.figure import Figure
from rdetoolkit.models.rde2types import RdeOutputResourcePath

from . import file_loader as fl
from .spectra_processor import ProcessedLoop

MAIN_IMAGE_LOOP_NUMBER: Final[int] = 2
"""Loop whose figure goes to main_image, counted from 1."""
SIFTED_SUFFIX: Final[str] = "_sifted"
FIGURE_DPI: Final[int] = 600
FIRST_SPECTRUM_COLOR: Final[tuple[float, float, float]] = (0.2, 0.2, 0.8)
LAST_SPECTRUM_COLOR: Final[tuple[float, float, float]] = (0.2, 0.8, 0.2)
# The original script gets this style from importing BFC_libs. ABCD does not set it.
FIGURE_STYLE: Final[dict[str, float | bool | str]] = {
    "axes.linewidth": 1.5,
    "legend.fontsize": 7,
    "xtick.top": True,
    "ytick.right": True,
    "xtick.direction": "in",
    "ytick.direction": "in",
    "xtick.major.size": 6.0,
    "ytick.major.size": 6.0,
    "xtick.major.width": 1.5,
    "ytick.major.width": 1.5,
}


def build_output_stem(name_format: str, config: fl.OwgConfig, loop_number: int) -> str:
    """Build the output file name of one loop, without the extension.

    Args:
        name_format (str): Name of the measurement files, with {} for the file number.
        config (fl.OwgConfig): Settings. Uses ref and normalize.
        loop_number (int): Loop number, counted from 1.

    Returns:
        str: File name without the extension.

    Example:
        >>> build_output_stem("test-20_{}Pos0.abso", config, 1)   # ref 1, normalize true
        'test-20_Pos0_refd-1_normd_1'
    """
    output_stem = Path(name_format.format("")).stem
    if config.ref != 0:
        output_stem += f"_refd-{config.ref}"
    if config.normalize:
        output_stem += "_normd"
    return f"{output_stem}_{loop_number}"


def blend_color(fraction: float) -> tuple[float, float, float]:
    """Mix the colors of the first and the last spectrum.

    Args:
        fraction (float): 0 for the first color, 1 for the last color.

    Returns:
        tuple[float, float, float]: Red, green and blue, each from 0 to 1.
    """
    red, green, blue = (
        first * (1 - fraction) + last * fraction
        for first, last in zip(FIRST_SPECTRUM_COLOR, LAST_SPECTRUM_COLOR)
    )
    return red, green, blue


def draw_spectra(spectra: sis.SIS_OWG_Spectra, is_normalized: bool) -> Figure:
    """Draw the spectra of one loop in one figure.

    Args:
        spectra (sis.SIS_OWG_Spectra): Spectra to draw.
        is_normalized (bool): Whether the spectra are normalized. Sets the y label.

    Returns:
        Figure: The figure, not registered in pyplot, so it needs no closing.
    """
    fig = Figure(figsize=(6, 3))
    ax = fig.add_axes((0.15, 0.2, 0.65, 0.7))
    ax.set_xlabel("Wavelength [nm]")
    if is_normalized:
        ax.set_ylabel("Normd. absorption")
    else:
        ax.set_ylabel("Absorption [a.u.]")

    for index, spectrum in enumerate(spectra.data):
        color = blend_color(index / len(spectra.data))
        ax.plot(spectrum.x, spectrum.y, c=color, lw=1.0, label=spectrum.data_name)

    ax.set_xlim(ax.dataLim.intervalx)
    y_min, y_max = ax.dataLim.intervaly
    y_range = y_max - y_min
    ax.set_ylim(y_min - y_range * 0.02, y_max + y_range * 0.1)

    # Put the legend outside the axes, touching their upper right corner.
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), borderaxespad=0.0)
    return fig


def save_outputs(
    processed_loops: Sequence[ProcessedLoop],
    name_format: str,
    config: fl.OwgConfig,
    resource_paths: RdeOutputResourcePath,
) -> None:
    """Save two CSV files and one figure per loop into the RDE output folders.

    struct gets every spectrum (.csv) and the sifted spectra (_sifted.csv).
    main_image gets the figure of the second loop, and other_image gets the others.
    With a single loop, its figure goes to main_image.

    Args:
        processed_loops (Sequence[ProcessedLoop]): Processed spectra of each loop.
        name_format (str): Name of the measurement files, with {} for the file number.
        config (fl.OwgConfig): Settings. Used for the file names and the y label.
        resource_paths (RdeOutputResourcePath): RDE output folders.
    """
    main_image_loop_number = min(MAIN_IMAGE_LOOP_NUMBER, len(processed_loops))
    for loop_number, processed_loop in enumerate(processed_loops, start=1):
        output_stem = build_output_stem(name_format, config, loop_number)
        processed_loop.all_spectra.to_df().to_csv(
            resource_paths.struct / f"{output_stem}.csv"
        )
        processed_loop.sifted_spectra.to_df().to_csv(
            resource_paths.struct / f"{output_stem}{SIFTED_SUFFIX}.csv"
        )

        image_dir = resource_paths.other_image
        if loop_number == main_image_loop_number:
            image_dir = resource_paths.main_image
        # Matplotlib reads the tick style while saving, so savefig stays inside.
        with rc_context(FIGURE_STYLE):
            fig = draw_spectra(processed_loop.sifted_spectra, config.normalize)
            fig.savefig(image_dir / f"{output_stem}.png", dpi=FIGURE_DPI)
