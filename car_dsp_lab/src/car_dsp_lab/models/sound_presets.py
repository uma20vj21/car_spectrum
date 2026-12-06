"""Documented program names with independently designed, illustrative parameters.

No numerical value below was copied from, measured on, or reverse engineered
from an original head unit. See docs/RESEARCH.md for the source/interpretation split.
"""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Preset:
    maker: str
    name: str
    description: str
    taps_ms: tuple[float, ...]
    early: float
    decay_s: float
    late: float
    pre_ms: float = 35
    echo_ms: float = 0
    feedback: float = 0
    echo: float = 0
    tail_hz: tuple[float, float] = (180, 6500)
    diffusion_ms: float = 12
    width: float = 0.85
    seed: int = 318


K = "KENWOOD DPX-770MD (1998/99)"
PRESETS: dict[str, Preset] = {
    "k_stadium": Preset(
        K,
        "Stadium",
        "大きな空間の遅い反射と弾む反響。",
        (85, 143, 221, 337),
        1.16,
        1.8,
        0.62,
        110,
        275,
        0.48,
        0.40,
        tail_hz=(250, 4000),
        diffusion_ms=80,
        width=1.0,
        seed=101,
    ),
    "k_hall": Preset(
        K,
        "Concert Hall",
        "広いホールの反射と長めの残響。",
        (32, 59, 96, 143),
        0.96,
        2.6,
        1.05,
        50,
        tail_hz=(80, 6800),
        diffusion_ms=42,
        width=0.96,
        seed=202,
    ),
    "k_live": Preset(
        K,
        "Live House",
        "中規模のステージに近い反射。",
        (17, 31, 49, 77),
        1.02,
        0.95,
        0.64,
        27,
        tail_hz=(150, 7800),
        diffusion_ms=12,
        width=0.8,
        seed=303,
    ),
    "k_theater": Preset(
        K,
        "Theater",
        "やや暗い音色と包まれる余韻。",
        (29, 43, 70, 105),
        0.76,
        1.3,
        0.72,
        39,
        tail_hz=(110, 4200),
        diffusion_ms=25,
        width=0.65,
        seed=404,
    ),
    "k_disco": Preset(
        K,
        "Disco",
        "大規模なディスコホールの反射とリズミカルな反響。",
        (24, 48, 96, 144),
        1.08,
        1.15,
        0.58,
        26,
        160,
        0.40,
        0.33,
        tail_hz=(80, 6100),
        diffusion_ms=16,
        width=0.9,
        seed=505,
    ),
    "k_club": Preset(
        K,
        "Club Disco",
        "小規模なディスコホール。短い反射でビートを明瞭に。",
        (12, 23, 39, 62),
        0.96,
        0.48,
        0.36,
        17,
        110,
        0.20,
        0.14,
        tail_hz=(140, 7200),
        diffusion_ms=5,
        width=0.78,
        seed=606,
    ),
    "k_jazz": Preset(
        K,
        "Jazz Club",
        "演奏が近い小空間。",
        (14, 27, 43, 66),
        0.78,
        0.68,
        0.50,
        21,
        tail_hz=(120, 5200),
        diffusion_ms=8,
        width=0.7,
        seed=707,
    ),
    "k_studio": Preset(
        K,
        "Studio",
        "残響の少ない録音室。",
        (8, 14, 23, 37),
        0.40,
        0.14,
        0.045,
        8,
        tail_hz=(250, 6000),
        diffusion_ms=3,
        width=0.4,
        seed=808,
    ),
    "k_listening": Preset(
        K,
        "Listening",
        "原音を中心に、控えめな反射で整えるリスニングルーム。",
        (6, 12, 21, 34),
        0.31,
        0.32,
        0.18,
        14,
        tail_hz=(100, 4400),
        diffusion_ms=6,
        width=0.55,
        seed=909,
    ),
    "k_church": Preset(
        K,
        "Church",
        "大聖堂を思わせる長い余韻。小編成のクラシック向け。",
        (51, 97, 159, 243),
        1.02,
        4.15,
        1.18,
        72,
        333,
        0.32,
        0.13,
        tail_hz=(65, 7600),
        diffusion_ms=80,
        width=1.0,
        seed=1010,
    ),
    "k_bypass": Preset(K, "Bypass", "効果音を加えない。", (), 0, 0, 0, 0),
}


@dataclass(frozen=True)
class Settings:
    preset_key: str = "k_hall"
    nuance: str = "Mid"
    dbb_step: int = 2
    room: str = "Medium"  # Speaker-distance adaptation, not hall volume.
    position: str = "All"
    early_pct: int = 100
    late_pct: int = 100
    echo_pct: int = 100
    rear_pct: int = 100
    bass_db: float = 0
    treble_db: float = 0
    compression: int = 0
    eq_model: str = "kenwood"
    eq_mode: str = "Flat"
    eq_gains: tuple[float, ...] = (0,) * 9


def with_preset(current: Settings, key: str) -> Settings:
    if key not in PRESETS:
        raise KeyError(key)
    return replace(
        current,
        preset_key=key,
        early_pct=100,
        late_pct=100,
        echo_pct=100,
        rear_pct=100,
    )
