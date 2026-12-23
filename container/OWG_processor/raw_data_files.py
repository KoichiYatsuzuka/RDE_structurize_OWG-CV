# %%
"""Select the .abso files among the registered files and find their common name format."""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from rdetoolkit.exceptions import StructuredError

ABSO_EXTENSION: Final[str] = ".abso"
# The file number is the run of digits directly before "Pos0", in any letter case.
FILE_NUMBER_PATTERN: Final[re.Pattern[str]] = re.compile(
    "(?P<before>.*?)(?P<file_number>[0-9]+)(?P<after>pos0.*)", re.IGNORECASE
)
ERROR_CODE_MEASUREMENT_FILE_NOT_FOUND: Final[int] = 12
ERROR_CODE_NAME_FORMAT: Final[int] = 13
MAX_NAMES_IN_MESSAGE: Final[int] = 5


class RawDataNameFormatError(StructuredError):
    """The names of the .abso files do not share one format.

    It is a StructuredError, so RDE reports its message and code to the user.

    Members:
        emsg (str): Error message.
        ecode (int): Error code, always ERROR_CODE_NAME_FORMAT.
    """

    def __init__(self, message: str) -> None:
        """Set the message and the fixed error code.

        Args:
            message (str): Error message shown to the user.
        """
        super().__init__(message, ERROR_CODE_NAME_FORMAT)


@dataclass(frozen=True)
class AbsoFiles:
    """The .abso files of one measurement.

    Members:
        name_format (str): Common file name, with {} in place of the file number.
        path_by_number (Mapping[int, Path]): Path of each file, by file number.
    """

    name_format: str
    path_by_number: Mapping[int, Path]


def collect_abso_files(raw_files: Iterable[Path]) -> AbsoFiles:
    """Select the .abso files and check that only the file number differs in their names.

    Args:
        raw_files (Iterable[Path]): Registered files. Other extensions are ignored.

    Returns:
        AbsoFiles: The common name format and the path of each file number.

    Raises:
        StructuredError: There is no .abso file (code 12).
        RawDataNameFormatError: A name has no number directly before "Pos0", or the
            names differ in something other than that number (code 13).

    Example:
        >>> collect_abso_files([Path("a_1Pos0.abso"), Path("a_2Pos0.abso"), Path("cv.mpt")])
        AbsoFiles(name_format='a_{}Pos0.abso',
                  path_by_number={1: Path('a_1Pos0.abso'), 2: Path('a_2Pos0.abso')})
    """
    abso_paths = [path for path in raw_files if path.suffix.lower() == ABSO_EXTENSION]
    if not abso_paths:
        raise StructuredError(
            f"登録されたファイルに {ABSO_EXTENSION} ファイルがありません",
            ERROR_CODE_MEASUREMENT_FILE_NOT_FOUND,
        )

    path_by_number: dict[int, Path] = {}
    file_count_by_format: Counter[str] = Counter()
    unnumbered_names: list[str] = []
    for path in abso_paths:
        name_match = FILE_NUMBER_PATTERN.fullmatch(path.name)
        if name_match is None:
            unnumbered_names.append(path.name)
            continue
        # A brace in the name itself is doubled, so that format() leaves it as it is.
        before, after = (
            name_match[part].replace("{", "{{").replace("}", "}}")
            for part in ("before", "after")
        )
        file_count_by_format[f"{before}{{}}{after}"] += 1
        path_by_number[int(name_match["file_number"])] = path

    if unnumbered_names or len(file_count_by_format) != 1:
        raise RawDataNameFormatError(
            build_format_error_message(file_count_by_format, unnumbered_names)
        )
    name_format = next(iter(file_count_by_format))
    return AbsoFiles(name_format, path_by_number)


def build_format_error_message(
    file_count_by_format: Counter[str], unnumbered_names: list[str]
) -> str:
    """Describe which file names do not fit one common format.

    Args:
        file_count_by_format (Counter[str]): Number of files of each name format.
        unnumbered_names (list[str]): Names without a number directly before "Pos0".

    Returns:
        str: Error message, listing at most MAX_NAMES_IN_MESSAGE items of each kind.
    """
    message = f"{ABSO_EXTENSION} ファイルの名前の形式が合いません。"
    if len(file_count_by_format) > 1:
        shown_formats = ", ".join(
            f"{name_format}（{file_count} 個）"
            for name_format, file_count in file_count_by_format.most_common(
                MAX_NAMES_IN_MESSAGE
            )
        )
        message += (
            f"番号以外の部分が異なる名前が {len(file_count_by_format)} 種類あります: "
            f"{shown_formats}。"
        )
    if unnumbered_names:
        shown_names = ", ".join(unnumbered_names[:MAX_NAMES_IN_MESSAGE])
        message += (
            f"Pos0 の直前に番号がない名前が {len(unnumbered_names)} 個あります: {shown_names}。"
        )
    return message
