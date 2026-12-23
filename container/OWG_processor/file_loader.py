# %%
"""
添付ファイルの設定 JSON（bind_config.json）を読み込み、各ファイルの電位ラベルを計算する。
codes/file_managers の複製。サーバーから codes 以下を参照できないため、ここにも置く。

JSON の構成（file_path は不要。書いてあっても使わない）:
    file_pick                   読み込むファイル番号の選び方
        begin_number   (int)    最初のファイル番号
        end_number     (int)    最後のファイル番号（この番号も含む）
        step_number    (int)    ファイル番号の間隔
        loop_num       (int)    ループ回数（1 以上）。begin_number から end_number までに
                                CV が何回ループしているか。読み込み時に各周の file_pick に分割し、
                                周の境目のファイルは前の周の最後と次の周の最初の両方に入れる
    wavelength_range            使う波長範囲
        begin_wavelength (float) 下限 [nm]（整数で書いてもよい）
        end_wavelength   (float) 上限 [nm]（整数で書いてもよい）
    normalize          (bool)   スペクトルを規格化するか
    ref                (int)    差し引きに使う参照スペクトルの位置。0 なら差し引かない。
                                1 以上なら、各周で読み込んだスペクトルの ref 番目（1 始まり、
                                ファイル番号ではない）を、その周の全スペクトルから差し引く。
                                出力ファイル名に _refd-{ref} が付く
    CV_condition                CV の条件（各ファイルの電位ラベルの計算に使う）
        start          (float)  開始電位
        E1             (float)  1 つ目の折り返し電位
        E2             (float)  2 つ目の折り返し電位
        scan_rate_mVps (float)  掃引速度 [mV/s]
    spec_interval_sec  (float)  スペクトルの取得間隔 [s]（電位ラベルの計算に使う）
    spec_CV_start_num  (int)    CV 測定が始まったときのファイル番号。この番号を CV_condition.start の電位とみなす
                                （電位ラベルの計算に使う）
"""

import json
import warnings
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Final

from rdetoolkit.exceptions import StructuredError

CONFIG_FILE_NAME: Final[str] = "bind_config.json"
ERROR_CODE_CONFIG_NOT_FOUND: Final[int] = 10
ERROR_CODE_CONFIG_INVALID: Final[int] = 11


@dataclass(frozen=True)
class FilePick:
    """
    1 周分の読み込むファイル番号の選び方。
    JSON の file_pick を split_file_pick_by_loop で loop_num 周に分けたものの 1 つ。

    Members:
        begin_number (int): この周の最初のファイル番号。
        end_number (int): この周の最後のファイル番号（この番号も含む）。
            次の周の begin_number と同じ番号になる。
        step_number (int): ファイル番号の間隔。
    """

    begin_number: int
    end_number: int
    step_number: int


@dataclass(frozen=True)
class WavelengthRange:
    """
    使う波長範囲（JSON の wavelength_range）。

    Members:
        begin_wavelength (float): 下限 [nm]。
        end_wavelength (float): 上限 [nm]。
    """

    begin_wavelength: float
    end_wavelength: float


@dataclass(frozen=True)
class CVCondition:
    """
    CV の条件（JSON の CV_condition）。各ファイルの電位ラベルの計算に使う。

    Members:
        start (float): 開始電位。
        E1 (float): 1 つ目の折り返し電位。
        E2 (float): 2 つ目の折り返し電位。
        scan_rate_mVps (float): 掃引速度 [mV/s]。
    """

    start: float
    E1: float
    E2: float
    scan_rate_mVps: float


@dataclass(frozen=True)
class OwgConfig:
    """
    bind_config.json の中身を型付きで保持する。

    Members:
        file_pick (list[FilePick]): 周ごとの読み込むファイル番号の選び方。要素数が loop_num。
        last_file_number (int): JSON の file_pick.end_number。step_number 刻みで届かない番号のこともある。
        wavelength_range (WavelengthRange): 使う波長範囲。
        normalize (bool): スペクトルを規格化するか。
        ref (int): 差し引きに使う参照スペクトルの位置。0 なら差し引かない。1 以上なら、
            各周で読み込んだスペクトルの ref 番目（1 始まり、ファイル番号ではない）を、
            その周の全スペクトルから差し引く。
        cv_condition (CVCondition): CV の条件。
        spec_interval_sec (float): スペクトルの取得間隔 [s]。
        spec_CV_start_num (int): CV 測定が始まったときのファイル番号。

    Example:
        >>> config = load_config(Path("data/attachment"))
        >>> config.file_pick[0].end_number   # 11〜51 を 10 ずつ、loop_num 2 の場合
        31
    """

    file_pick: list[FilePick]
    last_file_number: int
    wavelength_range: WavelengthRange
    normalize: bool
    ref: int
    cv_condition: CVCondition
    spec_interval_sec: float
    spec_CV_start_num: int


class ConfigError(ValueError):
    """JSON のキーが足りない、または値の型が違うことを表す例外。"""


def read_value(section: dict[str, object], key: str, location: str) -> object:
    """
    section から key の値を取り出す。無ければ ConfigError を投げる。

    Args:
        section (dict[str, object]): JSON のオブジェクト（{...}）。
        key (str): 取り出すキー。
        location (str): エラーメッセージ用の親キー（例: "file_pick."）。最上位なら ""。

    Returns:
        object: 値。

    Example:
        >>> read_value({"ref": 1}, "ref", "")
        1
    """
    if key not in section:
        raise ConfigError(f"キー {location}{key} がありません")
    return section[key]


def read_section(section: dict[str, object], key: str, location: str) -> dict[str, object]:
    """
    section から key のオブジェクト（{...}）を取り出す。

    Args / Example は read_value と同じ。

    Raises:
        ConfigError: キーが無い、または値が {...} でない場合。
    """
    value = read_value(section, key, location)
    if not isinstance(value, dict):
        raise ConfigError(f"{location}{key} は {{...}} の形式で書いてください")
    sub_section: dict[str, object] = value
    return sub_section


def read_int(section: dict[str, object], key: str, location: str) -> int:
    """
    section から key の整数を取り出す。true / false は整数とみなさない。

    Raises:
        ConfigError: キーが無い、または値が整数でない場合。

    Example:
        >>> read_int({"ref": 1}, "ref", "")
        1
    """
    value = read_value(section, key, location)
    # Python では True / False も int なので、先に bool を除く
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{location}{key} = {json.dumps(value)} は整数で書いてください")
    return value


def read_float(section: dict[str, object], key: str, location: str) -> float:
    """
    section から key の数値を float として取り出す。整数で書かれていてもよい。

    Raises:
        ConfigError: キーが無い、または値が数値でない場合。

    Example:
        >>> read_float({"end_wavelength": 700}, "end_wavelength", "")
        700.0
    """
    value = read_value(section, key, location)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{location}{key} = {json.dumps(value)} は数値で書いてください")
    return float(value)


def read_bool(section: dict[str, object], key: str, location: str) -> bool:
    """
    section から key の真偽値を取り出す。

    Raises:
        ConfigError: キーが無い、または値が true / false でない場合。

    Example:
        >>> read_bool({"normalize": True}, "normalize", "")
        True
    """
    value = read_value(section, key, location)
    if not isinstance(value, bool):
        raise ConfigError(f"{location}{key} = {json.dumps(value)} は true / false で書いてください")
    return value


def read_positive_int(section: dict[str, object], key: str, location: str) -> int:
    """
    section から key の整数を取り出し、1 以上であることを確かめる。

    Raises:
        ConfigError: キーが無い、値が整数でない、または 1 未満の場合。

    Example:
        >>> read_positive_int({"loop_num": 2}, "loop_num", "file_pick.")
        2
    """
    value = read_int(section, key, location)
    if value < 1:
        raise ConfigError(f"{location}{key} = {value} は 1 以上の整数で書いてください")
    return value


def split_file_pick_by_loop(
    begin_number: int, end_number: int, step_number: int, loop_num: int
) -> list[FilePick]:
    """
    JSON の file_pick（begin_number〜end_number を step_number 間隔）を loop_num 周に等分する。
    周の境目のファイルは、前の周の最後と次の周の最初の両方に入る（境目だけ 2 回使う）。

    end_number が begin_number から step_number 刻みで届かない番号の場合は、
    range と同じく end_number を超えない最後のファイル番号までを使う。

    Args:
        begin_number (int): 最初のファイル番号。
        end_number (int): 最後のファイル番号（この番号も含む）。
        step_number (int): ファイル番号の間隔（1 以上）。
        loop_num (int): ループ回数（1 以上）。

    Returns:
        list[FilePick]: 周ごとの FilePick。要素数は loop_num。

    Raises:
        ConfigError: step_number が 1 未満、end_number が begin_number より小さい、
            またはファイル間の区間数（ファイル数 - 1）が loop_num で割り切れない場合。

    Example:
        >>> split_file_pick_by_loop(11, 51, 10, 2)
        [FilePick(begin_number=11, end_number=31, step_number=10),
         FilePick(begin_number=31, end_number=51, step_number=10)]
    """
    if step_number < 1:
        raise ConfigError(f"file_pick.step_number = {step_number} は 1 以上の整数で書いてください")
    if end_number < begin_number:
        raise ConfigError(
            f"file_pick.end_number（{end_number}）が begin_number（{begin_number}）より小さいです"
        )

    interval_count = len(range(begin_number, end_number + 1, step_number)) - 1
    if loop_num > 1 and (interval_count == 0 or interval_count % loop_num != 0):
        raise ConfigError(
            f"file_pick のファイル間の区間数 {interval_count}（ファイル数 {interval_count + 1} - 1）が"
            f" loop_num = {loop_num} で割り切れません。周の境目のファイルは前後の周で共有するので、"
            "ファイル数は loop_num × (1 周の区間数) + 1 になるように指定してください"
        )

    loop_span = interval_count // loop_num * step_number
    return [
        FilePick(
            begin_number=begin_number + loop_index * loop_span,
            end_number=begin_number + (loop_index + 1) * loop_span,
            step_number=step_number,
        )
        for loop_index in range(loop_num)
    ]


def parse_owg_config(root: dict[str, object]) -> OwgConfig:
    """
    JSON 全体（{...}）を OwgConfig に変換する。

    Args:
        root (dict[str, object]): JSON の最上位のオブジェクト。

    Returns:
        OwgConfig: 型付きの設定。

    Raises:
        ConfigError: キーが足りない、または値の型が違う場合。

    Example:
        >>> parse_owg_config(json.load(open("bind_config.json", encoding="utf-8"))).ref
        1
    """
    file_pick_section = read_section(root, "file_pick", "")
    wavelength_section = read_section(root, "wavelength_range", "")
    cv_section = read_section(root, "CV_condition", "")
    last_file_number = read_int(file_pick_section, "end_number", "file_pick.")
    return OwgConfig(
        file_pick=split_file_pick_by_loop(
            begin_number=read_int(file_pick_section, "begin_number", "file_pick."),
            end_number=last_file_number,
            step_number=read_int(file_pick_section, "step_number", "file_pick."),
            loop_num=read_positive_int(file_pick_section, "loop_num", "file_pick."),
        ),
        last_file_number=last_file_number,
        wavelength_range=WavelengthRange(
            begin_wavelength=read_float(wavelength_section, "begin_wavelength", "wavelength_range."),
            end_wavelength=read_float(wavelength_section, "end_wavelength", "wavelength_range."),
        ),
        normalize=read_bool(root, "normalize", ""),
        ref=read_int(root, "ref", ""),
        cv_condition=CVCondition(
            start=read_float(cv_section, "start", "CV_condition."),
            E1=read_float(cv_section, "E1", "CV_condition."),
            E2=read_float(cv_section, "E2", "CV_condition."),
            scan_rate_mVps=read_float(cv_section, "scan_rate_mVps", "CV_condition."),
        ),
        spec_interval_sec=read_float(root, "spec_interval_sec", ""),
        spec_CV_start_num=read_int(root, "spec_CV_start_num", ""),
    )


def load_config(attachment_dir: Path) -> OwgConfig:
    """
    添付ファイルのフォルダから bind_config.json を読み込み、OwgConfig にして返す。

    Args:
        attachment_dir (Path): 添付ファイルのフォルダ（resource_paths.attachment）。

    Returns:
        OwgConfig: 型付きの設定。

    Raises:
        StructuredError: JSON が見つからない（コード 10）、または JSON として読めない、
            {...} の形式でない、キーが足りない、値の型が違う場合（コード 11）。
            sys.exit では RDE に理由が残らないため、元の実装から変えている。

    Example:
        >>> load_config(Path("data/attachment")).wavelength_range.end_wavelength
        700.0
    """
    config_path = attachment_dir / CONFIG_FILE_NAME
    if not config_path.is_file():
        raise StructuredError(
            f"添付ファイルに {CONFIG_FILE_NAME} が見つかりません（探した場所: {attachment_dir}）",
            ERROR_CODE_CONFIG_NOT_FOUND,
        )

    # utf-8-sig は、メモ帳などが付ける BOM の有無によらず読める
    config_text = config_path.read_text(encoding="utf-8-sig")
    try:
        loaded_json: object = json.loads(config_text)
        if not isinstance(loaded_json, dict):
            raise ConfigError("中身が {...} の形式ではありません")
        root: dict[str, object] = loaded_json
        config = parse_owg_config(root)
    except (json.JSONDecodeError, ConfigError) as config_error:
        raise StructuredError(
            f"{CONFIG_FILE_NAME}: {config_error}", ERROR_CODE_CONFIG_INVALID
        ) from config_error
    return config


def to_exact_fraction(value: float) -> Fraction:
    """
    float を、JSON に書かれた 10 進表記どおりの分数にする。
    0.1 を 0.1000000000000000055... ではなく 1/10 として扱い、計算誤差を防ぐ。

    Args:
        value (float): JSON から読んだ数値。

    Returns:
        Fraction: 10 進表記どおりの分数。

    Example:
        >>> to_exact_fraction(0.1)
        Fraction(1, 10)
    """
    return Fraction(repr(value))


def calc_cv_potential(
        file_number: int,
        cv_start_file_number: int,
        cv_condition: CVCondition,
        spec_interval_sec: float,

    ) -> tuple[Fraction, int]:
    """
    ファイル番号に対応する CV の電位 [V] と掃引方向を計算する。

    電位は spec_CV_start_num のファイルで CV_condition.start から始まり、まず E1 へ向かう。
    その後は E1 と E2 の間を往復する。ファイル番号が 1 増えるごとに
    spec_interval_sec × scan_rate_mVps / 1000 [V] だけ進む。
    ちょうど折り返し電位にあるファイルは、そこへ到達した側の掃引方向とする。

    Args:
        file_number (int): ファイル番号。
        config (OwgConfig): 設定。cv_condition、spec_interval_sec、spec_CV_start_num を使う。

    Returns:
        tuple[Fraction, int]: (電位 [V], 掃引方向)。掃引方向は増大 +1、減少 -1、
            CV 開始前（file_number < spec_CV_start_num）は 0 で、電位は start とする。

    Raises:
        ValueError: E1 と E2 が等しい場合、または 1 ファイルあたりの電位変化が 0 以下の場合。

    Example:
        >>> # start 0.3, E1 0.8, E2 0.0, 0.1 V/ファイル, spec_CV_start_num 10 のとき
        >>> calc_cv_potential(11, config)
        (Fraction(2, 5), 1)
    """
    start_potential = to_exact_fraction(cv_condition.start)
    e1_potential = to_exact_fraction(cv_condition.E1)
    e2_potential = to_exact_fraction(cv_condition.E2)
    potential_step_per_file = (
        to_exact_fraction(spec_interval_sec)
        * to_exact_fraction(cv_condition.scan_rate_mVps)
        / 1000
    )
    if e1_potential == e2_potential:
        raise ValueError("CV_condition の E1 と E2 が同じ値です。往復の範囲が決まりません。")
    if potential_step_per_file <= 0:
        raise ValueError(
            "spec_interval_sec × scan_rate_mVps が 0 以下です。電位が進みません。"
        )

    elapsed_file_count = file_number - cv_start_file_number
    if elapsed_file_count < 0:
        return start_potential, 0
    swept_distance = elapsed_file_count * potential_step_per_file

    # 最初の区間: start → E1
    first_leg_length = abs(e1_potential - start_potential)
    if first_leg_length > 0 and swept_distance <= first_leg_length:
        first_direction = 1 if e1_potential > start_potential else -1
        return start_potential + first_direction * swept_distance, first_direction

    # 以降の区間: E1 → E2、E2 → E1 を交互に繰り返す
    leg_length = abs(e2_potential - e1_potential)
    distance_after_e1 = swept_distance - first_leg_length
    leg_index = distance_after_e1 // leg_length
    distance_in_leg = distance_after_e1 - leg_index * leg_length
    if distance_in_leg == 0 and leg_index > 0:
        # ちょうど折り返し電位: 到達した側の区間に含める
        leg_index -= 1
        distance_in_leg = leg_length
    leg_from, leg_to = (
        (e1_potential, e2_potential) if leg_index % 2 == 0 else (e2_potential, e1_potential)
    )
    leg_direction = 1 if leg_to > leg_from else -1
    return leg_from + leg_direction * distance_in_leg, leg_direction


def format_potential_label(potential: Fraction, direction: int) -> str:
    """
    電位を小数第二位まで（四捨五入）の文字列にし、単位 " V" と掃引方向の接尾辞を付ける。

    Args:
        potential (Fraction): 電位 [V]。
        direction (int): 掃引方向。増大 +1 → "_a"、減少 -1 → "_c"、CV 開始前 0 → 接尾辞なし。

    Returns:
        str: 電位ラベル。

    Example:
        >>> format_potential_label(Fraction(3, 10), 1)
        '0.30 V_a'
        >>> format_potential_label(Fraction(-125, 1000), -1)
        '-0.13 V_c'
    """
    potential_decimal = Decimal(potential.numerator) / Decimal(potential.denominator)
    rounded_potential = potential_decimal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded_potential == 0:
        # -0.004 などが "-0.00" にならないよう、符号を外す
        rounded_potential = abs(rounded_potential)
    direction_suffix = {1: "_a", -1: "_c", 0: ""}[direction]
    return f"{rounded_potential:f} V{direction_suffix}"


def build_potential_labels(
        file_pick: FilePick, 
        cv_condition: CVCondition,
        spec_interval_sec: float,
        cv_start_number: int
    ) -> list[str]:
    """
    1 周分の読み込む各ファイルに対応するラベル（例: "21_0.40 V_a"）のリストを作る。
    ラベルは「ファイル番号_電位ラベル」の形で、電位ラベルは format_potential_label で作る。

    ファイル番号は file_pick の begin_number から end_number まで（end_number を含む）、
    step_number 間隔で、processors.process が読み込むファイルと同じ順に並ぶ。
    begin_number が spec_CV_start_num より小さい場合は警告を出す。CV 開始前のファイルは
    start の電位で、接尾辞を付けない。

    Args:
        file_pick (FilePick): ラベルを作る周のファイル番号の選び方（config.file_pick の要素）。
        config (OwgConfig): 設定。電位の計算に cv_condition、spec_interval_sec、
            spec_CV_start_num を使う。

    Returns:
        list[str]: この周で読み込む各ファイルのラベル。

    Raises:
        ValueError: calc_cv_potential と同じ。

    Example:
        >>> # 1〜51 を 10 ずつ、loop_num 1 の場合
        >>> build_potential_labels(config.file_pick[0], config)
        ['1_0.30 V', '11_0.40 V_a', '21_0.20 V_c', '31_0.80 V_a', '41_0.20 V_a', '51_0.40 V_c']
    """
    if file_pick.begin_number < cv_start_number:
        warnings.warn(
            f"file_pick.begin_number（{file_pick.begin_number}）が spec_CV_start_num"
            f"（{cv_start_number}）より小さいです。"
            "CV 開始前のファイルは start の電位として、接尾辞を付けずに扱います。",
            stacklevel=2,
        )
    file_numbers = range(file_pick.begin_number, file_pick.end_number + 1, file_pick.step_number)
    return [
        f"{file_number}_{format_potential_label(*calc_cv_potential(file_number, cv_start_number, cv_condition, spec_interval_sec))}"
        for file_number in file_numbers
    ]
