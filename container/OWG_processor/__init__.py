# %%
from pathlib import Path

import rdetoolkit.models.rde2types as rde_types

from .file_loader import load_config
from .output_writer import save_outputs
from .raw_data_files import collect_abso_files
from .spectra_processor import process_all_loops


def process_all_OWG_spectra_with_potential_data(
        srcpaths: rde_types.RdeInputDirPaths, 
        resource_paths: rde_types.RdeOutputResourcePath
    ) -> None:
    """Wrap structured processing for OWG spectra.

    Args:
        srcpaths (RdeInputDirPaths): Paths to input resources for processing.
        resource_paths (RdeOutputResourcePath): Paths to output resources for saving results.

    Returns:
        None

    Notes:
        It requires bind_config.json in the attachment to run.
        A StructuredError is raised if it is missing.
        Only .abso files are used. A RawDataNameFormatError is raised if their names differ
        in anything other than the number directly before "Pos0".

    """

    # rdetoolkit always sets attachment. The type allows None only for other callers.
    attachment_dir = resource_paths.attachment or Path("data/attachment")
    config = load_config(attachment_dir)
    abso_files = collect_abso_files(resource_paths.rawfiles)
    processed_loops = process_all_loops(abso_files, config)
    save_outputs(processed_loops, abso_files.name_format, config, resource_paths)
