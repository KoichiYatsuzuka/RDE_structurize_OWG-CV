# %%
"""Label, reference-subtract and normalize the OWG spectra of each CV loop.

The calculation is the one in codes/OWG_processor, rewritten for ABCD.
"""

from dataclasses import dataclass
from pathlib import Path

import ABCD.data_object as do
import ABCD.UV_vis as uv
import ABCD.UV_vis.SIS_OWG as sis
import numpy as np
from rdetoolkit.exceptions import StructuredError

from . import file_loader as fl
from .raw_data_files import (
    ERROR_CODE_MEASUREMENT_FILE_NOT_FOUND,
    MAX_NAMES_IN_MESSAGE,
    AbsoFiles,
)


@dataclass(frozen=True)
class ProcessedLoop:
    """Processed spectra of one CV loop.

    Members:
        all_spectra (sis.SIS_OWG_Spectra): Spectra of every file number in the loop.
        sifted_spectra (sis.SIS_OWG_Spectra): The spectra at every step_number-th file.
            They are a subset of all_spectra, with the same values and names.
    """

    all_spectra: sis.SIS_OWG_Spectra
    sifted_spectra: sis.SIS_OWG_Spectra


def check_every_file_exists(abso_files: AbsoFiles, config: fl.OwgConfig) -> None:
    """Check that no file number between the first and the last is missing.

    Args:
        abso_files (AbsoFiles): Measurement files.
        config (fl.OwgConfig): Settings. Uses the first and the last file number.

    Raises:
        StructuredError: A file is missing (code 12).
    """
    first_file_number = config.file_pick[0].begin_number
    missing_names = [
        abso_files.name_format.format(file_number)
        for file_number in range(first_file_number, config.last_file_number + 1)
        if file_number not in abso_files.path_by_number
    ]
    if missing_names:
        shown_names = ", ".join(missing_names[:MAX_NAMES_IN_MESSAGE])
        raise StructuredError(
            f"測定ファイルが {len(missing_names)} 個見つかりません（先頭から: {shown_names}）",
            ERROR_CODE_MEASUREMENT_FILE_NOT_FOUND,
        )


def load_labeled_spectrum(
    file_path: Path, label: str, wavelength_range: fl.WavelengthRange
) -> uv.UV_VisSpectrum:
    """Load one .abso file and name the spectrum by its potential label.

    Args:
        file_path (Path): Measurement file.
        label (str): Name given to the spectrum, such as "21_0.80 V_a".
        wavelength_range (fl.WavelengthRange): Range of wavelengths kept.

    Returns:
        uv.UV_VisSpectrum: The spectrum.
    """
    spectrum = sis.SIS_OWG_Spectra.load_data(
        str(file_path),
        (wavelength_range.begin_wavelength, wavelength_range.end_wavelength),
    )[0]
    return uv.UV_VisSpectrum(label, spectrum.x, spectrum.y)


def subtract_and_normalize(
    spectra: list[uv.UV_VisSpectrum],
    reference: uv.UV_VisSpectrum | None,
    is_normalized: bool,
) -> list[uv.UV_VisSpectrum]:
    """Subtract the reference from every spectrum, then scale each one to 0-1.

    Args:
        spectra (list[uv.UV_VisSpectrum]): Spectra to process.
        reference (uv.UV_VisSpectrum | None): Spectrum to subtract. None subtracts nothing.
        is_normalized (bool): Whether to scale each spectrum to 0-1.

    Returns:
        list[uv.UV_VisSpectrum]: Processed spectra, in the same order.
    """
    processed_spectra: list[uv.UV_VisSpectrum] = []
    for spectrum in spectra:
        absorption = spectrum.y
        if reference is not None:
            absorption = uv.AbsorptionArray(spectrum.y - reference.y)
        # A constant spectrum (the reference minus itself) has no range to scale by.
        if is_normalized and not np.all(absorption == absorption[0]):
            absorption = absorption.normalize()
        processed_spectra.append(
            uv.UV_VisSpectrum(spectrum.data_name, spectrum.x, absorption)
        )
    return processed_spectra


def process_loop(
    abso_files: AbsoFiles,
    sifted_file_pick: fl.FilePick,
    last_file_number: int,
    config: fl.OwgConfig,
) -> ProcessedLoop:
    """Process one CV loop, keeping both every spectrum and the sifted ones.

    config.ref counts the sifted spectra, so both sets use the same reference spectrum.

    Args:
        abso_files (AbsoFiles): Measurement files.
        sifted_file_pick (fl.FilePick): File numbers of the sifted spectra of this loop.
        last_file_number (int): Last file number of this loop for the unsifted spectra.
        config (fl.OwgConfig): Settings.

    Returns:
        ProcessedLoop: Every spectrum of the loop and the sifted ones.

    Raises:
        StructuredError: config.ref is negative or exceeds the number of sifted
            spectra (code 11).
    """
    step_number = sifted_file_pick.step_number
    sifted_count = len(
        range(sifted_file_pick.begin_number, sifted_file_pick.end_number + 1, step_number)
    )
    if not 0 <= config.ref <= sifted_count:
        raise StructuredError(
            f"{fl.CONFIG_FILE_NAME}: ref = {config.ref} は 0 以上、"
            f"1 周のスペクトル数 {sifted_count} 以下にしてください",
            fl.ERROR_CODE_CONFIG_INVALID,
        )

    every_file_pick = fl.FilePick(sifted_file_pick.begin_number, last_file_number, 1)
    labels = fl.build_potential_labels(
        every_file_pick,
        config.cv_condition,
        config.spec_interval_sec,
        config.spec_CV_start_num,
    )
    raw_spectra: list[uv.UV_VisSpectrum] = []
    for index, label in enumerate(labels):
        file_path = abso_files.path_by_number[sifted_file_pick.begin_number + index]
        raw_spectra.append(load_labeled_spectrum(file_path, label, config.wavelength_range))

    # ref starts at 1 and counts every step_number-th spectrum.
    reference = None
    if config.ref > 0:
        reference = raw_spectra[(config.ref - 1) * step_number]
    all_spectra = subtract_and_normalize(raw_spectra, reference, config.normalize)
    sifted_spectra = all_spectra[::step_number][:sifted_count]

    return ProcessedLoop(
        all_spectra=bundle_spectra(all_spectra, abso_files.name_format),
        sifted_spectra=bundle_spectra(sifted_spectra, abso_files.name_format),
    )


def bundle_spectra(
    spectra: list[uv.UV_VisSpectrum], name_format: str
) -> sis.SIS_OWG_Spectra:
    """Bundle spectra into the ABCD container that converts them to one table.

    Args:
        spectra (list[uv.UV_VisSpectrum]): Spectra to bundle.
        name_format (str): File name recorded as the source.

    Returns:
        sis.SIS_OWG_Spectra: The bundled spectra.
    """
    return sis.SIS_OWG_Spectra(do.DataArray[uv.UV_VisSpectrum](spectra), name_format)


def process_all_loops(
    abso_files: AbsoFiles, config: fl.OwgConfig
) -> list[ProcessedLoop]:
    """Process every CV loop.

    Args:
        abso_files (AbsoFiles): Measurement files.
        config (fl.OwgConfig): Settings.

    Returns:
        list[ProcessedLoop]: One element per loop, in order of measurement.

    Raises:
        StructuredError: As in check_every_file_exists and process_loop.
    """
    check_every_file_exists(abso_files, config)
    processed_loops: list[ProcessedLoop] = []
    for sifted_file_pick in config.file_pick:
        last_file_number = sifted_file_pick.end_number
        # Files after the last step still belong to the last loop.
        if sifted_file_pick is config.file_pick[-1]:
            last_file_number = config.last_file_number
        processed_loops.append(
            process_loop(abso_files, sifted_file_pick, last_file_number, config)
        )
    return processed_loops
