from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import fontTools
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import _f_v_a_r, otTables
from fontTools.ttLib.woff2 import compress as compress_woff2

REPO_DIR = Path(__file__).resolve().parent
RESOURCES_DIR = REPO_DIR / "resources"
DIST_DIR = REPO_DIR / "dist"
REPORT_FILE = DIST_DIR / "build-report.json"

SS02_TAG = "ss02"
SS02_UI_NAME = "Thousands Separator"
SS03_TAG = "ss03"
SS03_UI_NAME = "Farsi Numeric Punctuation"
SS04_TAG = "ss04"
SS04_UI_NAME = "Phone Number"
SS05_TAG = "ss05"
SS05_UI_NAME = "Card Number"
SS06_TAG = "ss06"
SS06_UI_NAME = "IBAN Number"
GAPW_TAG = "GAPW"
GAPW_UI_NAME = "Group Gap"
GAPW_MIN = 0.0
GAPW_DEFAULT = 550.0
GAPW_MAX = 1200.0
GROUP_GAP_WIDTH = int(GAPW_DEFAULT)

# Support up to 39-digit integers (36 lookahead digits) and 24 fractional digits.
MAX_LOOKAHEAD_DIGITS = 36
MAX_FRAC_DIGITS = 24
MAX_MULTIDOT_SEGMENT = 4


@dataclass(frozen=True)
class FontVariant:
    key: str
    source_ttf: Path
    output_stem: str
    family_name: str
    ps_name: str


VARIANTS = (
    FontVariant(
        key="default",
        source_ttf=RESOURCES_DIR / "Vazirmatn[wght].ttf",
        output_stem="Vazirmatn-Format[wght]",
        family_name="Vazirmatn Format",
        ps_name="VazirmatnFormat-Regular",
    ),
    FontVariant(
        key="round-dots",
        source_ttf=RESOURCES_DIR / "Vazirmatn-RD[wght].ttf",
        output_stem="Vazirmatn-RD-Format[wght]",
        family_name="Vazirmatn RD Format",
        ps_name="VazirmatnRDFormat-Regular",
    ),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def shift_nested_lookup_indices(obj, delta: int, visited: set[int] | None = None) -> None:
    if visited is None:
        visited = set()
    obj_id = id(obj)
    if obj_id in visited:
        return
    visited.add(obj_id)

    if isinstance(obj, (otTables.SubstLookupRecord, otTables.PosLookupRecord)):
        obj.LookupListIndex += delta
        return
    if isinstance(obj, (list, tuple)):
        for item in obj:
            shift_nested_lookup_indices(item, delta, visited)
        return
    if hasattr(obj, "__dict__"):
        for key, value in obj.__dict__.items():
            if not key.startswith("_"):
                shift_nested_lookup_indices(value, delta, visited)


def collect_digit_groups(font: TTFont) -> tuple[list[str], list[str]]:
    glyph_set = set(font.getGlyphOrder())

    latin_candidates = [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "zero.tnum", "one.tnum", "two.tnum", "three.tnum", "four.tnum",
        "five.tnum", "six.tnum", "seven.tnum", "eight.tnum", "nine.tnum",
        "six.pnum", "eight.pnum",
        "zero.onum", "one.onum", "two.onum", "three.onum", "four.onum",
        "five.onum", "seven.onum", "nine.onum",
    ]
    farsi_arabic_candidates = [
        "uni06F0", "uni06F1", "uni06F2", "uni06F3", "uni06F4",
        "uni06F5", "uni06F6", "uni06F7", "uni06F8", "uni06F9",
        "uni06F0.tnum", "uni06F1.tnum", "uni06F2.tnum", "uni06F3.tnum", "uni06F4.tnum",
        "uni06F5.tnum", "uni06F6.tnum", "uni06F7.tnum", "uni06F8.tnum", "uni06F9.tnum",
        "uni06F4.locl", "uni06F4.locl.tnum", "uni06F7.locl", "uni06F7.locl.tnum",
        "uni0660", "uni0661", "uni0662", "uni0663", "uni0664",
        "uni0665", "uni0666", "uni0667", "uni0668", "uni0669",
        "uni0660.tnum", "uni0661.tnum", "uni0662.tnum", "uni0663.tnum", "uni0664.tnum",
        "uni0665.tnum", "uni0666.tnum", "uni0667.tnum", "uni0668.tnum", "uni0669.tnum",
    ]

    latin_digits = [g for g in latin_candidates if g in glyph_set]
    farsi_digits = [g for g in farsi_arabic_candidates if g in glyph_set]

    for required in ("comma", "period", "plus", "I", "i", "R", "r", "uni066B", "uni066C"):
        if required not in glyph_set:
            raise RuntimeError(f"Required glyph '{required}' is missing from font")

    return latin_digits, farsi_digits


def filter_existing(candidates: list[str], glyph_set: set[str]) -> list[str]:
    return [g for g in candidates if g in glyph_set]


def collect_letter_glyphs(font: TTFont, excluded: set[str]) -> list[str]:
    cmap = font.getBestCmap()
    letter_cps = {
        cp for cp in cmap if unicodedata.category(chr(cp)).startswith("L")
    }
    options = Options()
    options.notdef_glyph = False
    options.notdef_outline = False
    options.recommended_glyphs = False
    options.layout_closure = True

    subsetter = Subsetter(options=options)
    subsetter.populate(unicodes=letter_cps)
    subsetter._closure_glyphs(font)

    order = font.getReverseGlyphMap()
    glyphs = [
        g for g in subsetter.glyphs_gsubed
        if g != ".notdef" and g not in excluded and g in order
    ]
    glyphs.sort(key=lambda g: order[g])
    return glyphs


def build_feature_code(
    font: TTFont,
    latin_digits: list[str],
    farsi_digits: list[str],
    letter_glyphs: list[str],
) -> str:
    glyph_set = set(font.getGlyphOrder())
    all_digits = latin_digits + farsi_digits
    lat_0 = filter_existing(["zero", "zero.tnum", "zero.onum"], glyph_set)
    lat_8 = filter_existing(["eight", "eight.tnum", "eight.pnum"], glyph_set)
    lat_9 = filter_existing(["nine", "nine.tnum", "nine.onum"], glyph_set)
    fa_0 = filter_existing(["uni06F0", "uni06F0.tnum", "uni0660", "uni0660.tnum"], glyph_set)
    fa_8 = filter_existing(["uni06F8", "uni06F8.tnum", "uni0668", "uni0668.tnum"], glyph_set)
    fa_9 = filter_existing(["uni06F9", "uni06F9.tnum", "uni0669", "uni0669.tnum"], glyph_set)

    lines = [
        "languagesystem DFLT dflt;",
        f"@LAT_D = [{' '.join(latin_digits)}];",
        f"@FA_D = [{' '.join(farsi_digits)}];",
        f"@ALL_D = [{' '.join(all_digits)}];",
        f"@LAT_0 = [{' '.join(lat_0)}];",
        f"@LAT_8 = [{' '.join(lat_8)}];",
        f"@LAT_9 = [{' '.join(lat_9)}];",
        f"@FA_0 = [{' '.join(fa_0)}];",
        f"@FA_8 = [{' '.join(fa_8)}];",
        f"@FA_9 = [{' '.join(fa_9)}];",
        f"@LETTERS = [{' '.join(letter_glyphs)}];",
        "@DEC = [period uni066B];",
        "",
        # --- Helper single substitutions for ss01 ---
        "lookup to_farsi_dec {",
        "  sub period by uni066B;",
        "} to_farsi_dec;",
        "",
        "lookup to_farsi_comma {",
        "  sub comma by uni066C;",
        "} to_farsi_comma;",
        "",
        # --- ss01 contextual decimal (.) -> (٫) ---
        "lookup ss01_farsi_dec {",
        "  ignore sub @LETTERS period' @ALL_D;",
        "  ignore sub period period';",
        "  ignore sub period' period;",
    ]
    for seg_len in range(1, MAX_MULTIDOT_SEGMENT + 1):
        digits_seg = " ".join(["@ALL_D"] * seg_len)
        lines.append(f"  ignore sub period {digits_seg} period' @ALL_D;")
        lines.append(f"  ignore sub period' {digits_seg} period @ALL_D;")
    lines.extend([
        "  sub period' lookup to_farsi_dec @ALL_D;",
        "} ss01_farsi_dec;",
        "",
        # --- ss01 contextual thousands comma (,) -> (٬) ---
        "lookup ss01_farsi_comma {",
        "  ignore sub @ALL_D comma' @ALL_D @ALL_D @ALL_D @ALL_D;",
        "  sub @ALL_D comma' lookup to_farsi_comma @ALL_D @ALL_D @ALL_D;",
        "} ss01_farsi_comma;",
        "",
        # --- Helper multiple substitutions for ss02 ---
        "lookup insert_latin_comma {",
    ])
    for g in latin_digits:
        lines.append(f"  sub {g} by {g} comma;")
    lines.extend([
        "} insert_latin_comma;",
        "",
        "lookup insert_farsi_sep {",
    ])
    for g in farsi_digits:
        lines.append(f"  sub {g} by {g} uni066C;")
    lines.extend(["} insert_farsi_sep;", ""])

    # Self-substitution lookup used to mark multi-digit runs as UNSAFE_TO_BREAK in
    # HarfBuzz so incremental editors (e.g. Chromium <input>) re-shape the whole
    # number when digits are appended to a short prefix like "123", "0912", or "+98".
    noop_glyphs = all_digits + ["comma", "period", "plus", "I", "i", "R", "r", "uni066B", "uni066C"]
    lines.append("lookup noop_num_chain {")
    for g in noop_glyphs:
        lines.append(f"  sub {g} by {g};")
    lines.extend(["} noop_num_chain;", ""])

    def build_grouping_lookup(name: str, cls: str, insert_lookup: str) -> list[str]:
        block = [f"lookup {name} {{"]
        # Prevent grouping inside decimal fractional parts (e.g. 1234.5678 -> 1,234.5678).
        for frac_offset in range(MAX_FRAC_DIGITS):
            backtrack = " ".join(["@DEC"] + [cls] * frac_offset)
            block.append(f"  ignore sub {backtrack} {cls}';")

        # Ignore digits when more than MAX_LOOKAHEAD_DIGITS digits follow.
        block.append(
            f"  ignore sub {cls}' " + " ".join([cls] * (MAX_LOOKAHEAD_DIGITS + 1)) + ";"
        )

        for k in range(MAX_LOOKAHEAD_DIGITS, 2, -3):
            lookahead_exact = " ".join([cls] * k)
            block.append(f"  sub {cls}' lookup {insert_lookup} {lookahead_exact};")
            if k > 3:
                lookahead_ignore = " ".join([cls] * (k - 2))
                block.append(f"  ignore sub {cls}' {lookahead_ignore};")
        block.append(f"}} {name};")
        return block

    lines.extend(build_grouping_lookup("thousands_latin", "@LAT_D", "insert_latin_comma"))
    lines.append("")
    lines.extend(build_grouping_lookup("thousands_farsi", "@FA_D", "insert_farsi_sep"))
    lines.extend([
        "",
        # Unconditional conversion placed after ss02 so auto-inserted commas also localize.
        "lookup ss03_farsi_punct {",
        "  sub period by uni066B;",
        "  sub comma by uni066C;",
        "} ss03_farsi_punct;",
        "",
        "lookup chain_num_unsafe {",
        "  sub plus' lookup noop_num_chain @ALL_D;",
        "  sub @ALL_D' lookup noop_num_chain [@ALL_D @DEC comma uni066C];",
        "  sub [@DEC comma uni066C]' lookup noop_num_chain @ALL_D;",
        "} chain_num_unsafe;",
        "",
        "lookup chain_iban_unsafe {",
        "  sub [I i]' lookup noop_num_chain [R r];",
        "  sub [R r]' lookup noop_num_chain @ALL_D;",
        "  sub @ALL_D' lookup noop_num_chain @ALL_D;",
        "} chain_iban_unsafe;",
        "",
        "feature ss01 {",
        "  lookup ss01_farsi_dec;",
        "  lookup ss01_farsi_comma;",
        "  lookup chain_num_unsafe;",
        "} ss01;",
        "",
        f"feature {SS02_TAG} {{",
        "  lookup thousands_latin;",
        "  lookup thousands_farsi;",
        "  lookup chain_num_unsafe;",
        f"}} {SS02_TAG};",
        "",
        f"feature {SS03_TAG} {{",
        "  lookup ss03_farsi_punct;",
        f"}} {SS03_TAG};",
        "",
        # --- GPOS grouped number spacing (ss04, ss05, ss06) ---
        "lookup add_group_gap {",
        f"  pos @ALL_D <0 0 {GROUP_GAP_WIDTH} 0>;",
        "} add_group_gap;",
        "",
    ])

    phone_lookups: list[str] = []
    card_lookups: list[str] = []
    iban_lookups: list[str] = []

    def add_gap_rule_lookup(
        bucket: list[str],
        name: str,
        blocker_cls: str,
        backtrack: list[str],
        target_cls: str,
        max_lookahead_overflow: int,
        digit_cls: str,
    ) -> None:
        bucket.append(name)
        bt = " ".join(backtrack)
        overflow = " ".join([digit_cls] * max_lookahead_overflow)
        lines.extend([
            f"lookup {name} {{",
            f"  ignore pos {blocker_cls} {bt} {target_cls}' {digit_cls};",
            f"  ignore pos {bt} {target_cls}' {overflow};",
            f"  pos {bt} {target_cls}' lookup add_group_gap {digit_cls};",
            f"}} {name};",
            "",
        ])

    for prefix, c0, c8, c9, cd in (
        ("lat", "@LAT_0", "@LAT_8", "@LAT_9", "@LAT_D"),
        ("fa", "@FA_0", "@FA_8", "@FA_9", "@FA_D"),
    ):
        # ss04 Phone: 09xx xxx xx xx (5..11 digits; gaps after 4th, 7th, 9th)
        for gap_idx, bt_digits, overflow in (
            (4, [c0, c9, cd], 8),
            (7, [c0, c9] + [cd] * 4, 5),
            (9, [c0, c9] + [cd] * 6, 3),
        ):
            add_gap_rule_lookup(
                phone_lookups,
                f"phone_{prefix}_09_g{gap_idx}",
                f"[{cd} plus]",
                bt_digits,
                cd,
                overflow,
                cd,
            )

        # ss04 Phone: +98 xxx xxx xx xx (3..12 digits after '+'; gaps after 2nd, 5th, 8th, 10th)
        add_gap_rule_lookup(
            phone_lookups,
            f"phone_{prefix}_98_g2",
            cd,
            ["plus", c9],
            c8,
            11,
            cd,
        )
        for gap_idx, extra_digits, overflow in ((5, 2, 8), (8, 5, 5), (10, 7, 3)):
            add_gap_rule_lookup(
                phone_lookups,
                f"phone_{prefix}_98_g{gap_idx}",
                cd,
                ["plus", c9, c8] + [cd] * extra_digits,
                cd,
                overflow,
                cd,
            )

        # ss05 Card Number: xxxx xxxx xxxx xxxx (5..16 digits; gaps after 4th, 8th, 12th)
        for gap_idx, overflow in ((4, 13), (8, 9), (12, 5)):
            add_gap_rule_lookup(
                card_lookups,
                f"card16_{prefix}_g{gap_idx}",
                cd,
                [cd] * (gap_idx - 1),
                cd,
                overflow,
                cd,
            )

        # ss06 IBAN: xx xxxx xxxx xxxx xxxx xxxx xx (3..24 digits; gaps after 2, 6, 10, 14, 18, 22)
        for gap_idx in (2, 6, 10, 14, 18, 22):
            add_gap_rule_lookup(
                iban_lookups,
                f"iban24_{prefix}_g{gap_idx}",
                cd,
                [cd] * (gap_idx - 1),
                cd,
                25 - gap_idx,
                cd,
            )

    for tag, gsub_unsafe_lookup, gpos_lookups in (
        (SS04_TAG, "chain_num_unsafe", phone_lookups),
        (SS05_TAG, "chain_num_unsafe", card_lookups),
        (SS06_TAG, "chain_iban_unsafe", iban_lookups),
    ):
        lines.append(f"feature {tag} {{")
        lines.append(f"  lookup {gsub_unsafe_lookup};")
        for name in gpos_lookups:
            lines.append(f"  lookup {name};")
        lines.append(f"}} {tag};")
        lines.append("")
    return "\n".join(lines)


def next_available_name_id(font: TTFont, start: int = 256) -> int:
    used = {record.nameID for record in font["name"].names}
    candidate = start
    while candidate in used:
        candidate += 1
    return candidate


def update_name_table(
    font: TTFont, variant: FontVariant, ui_names: dict[int, str]
) -> None:
    name_table = font["name"]
    version_str = "33.003"
    for nr in name_table.names:
        if nr.nameID == 5 and nr.platformID == 3:
            text = nr.toUnicode()
            if text.startswith("Version "):
                version_str = text.split("Version ", 1)[1].strip()
            break

    replacements = {
        1: variant.family_name,
        3: f"{version_str};    ;{variant.ps_name}",
        4: f"{variant.family_name} Regular",
        6: variant.ps_name,
    }
    for nr in name_table.names:
        if nr.nameID in replacements:
            nr.string = replacements[nr.nameID]

    for name_id, label in ui_names.items():
        name_table.setName(label, name_id, 3, 1, 0x0409)


def merge_ot_table(
    target_table,
    temp_table,
    extend_tags: tuple[str, ...],
    add_tags: dict[str, int | None],
) -> tuple[int, int]:
    for tag in add_tags:
        if any(fr.FeatureTag == tag for fr in target_table.FeatureList.FeatureRecord):
            raise RuntimeError(f"Feature '{tag}' already exists in target table")

    base_lookup_index = len(target_table.LookupList.Lookup)
    new_lookups = list(temp_table.LookupList.Lookup)
    for lookup in new_lookups:
        shift_nested_lookup_indices(lookup, base_lookup_index)

    target_table.LookupList.Lookup.extend(new_lookups)
    target_table.LookupList.LookupCount = len(target_table.LookupList.Lookup)

    temp_by_tag = {fr.FeatureTag: fr for fr in temp_table.FeatureList.FeatureRecord}

    added_records = []
    tracked_records = []

    for tag in extend_tags:
        if tag not in temp_by_tag:
            continue
        new_indices = [
            idx + base_lookup_index for idx in temp_by_tag[tag].Feature.LookupListIndex
        ]
        existing = [
            fr for fr in target_table.FeatureList.FeatureRecord if fr.FeatureTag == tag
        ]
        if len(existing) != 1:
            raise RuntimeError(f"Expected 1 existing '{tag}' record, found {len(existing)}")
        record = existing[0]
        record.Feature.LookupListIndex.extend(new_indices)
        record.Feature.LookupCount = len(record.Feature.LookupListIndex)
        tracked_records.append(record)

    for tag, ui_name_id in add_tags.items():
        if tag not in temp_by_tag:
            continue
        record = temp_by_tag[tag]
        record.Feature.LookupListIndex = [
            idx + base_lookup_index for idx in record.Feature.LookupListIndex
        ]
        record.Feature.LookupCount = len(record.Feature.LookupListIndex)
        if ui_name_id is not None:
            feature_params = otTables.FeatureParamsStylisticSet()
            feature_params.Version = 0
            feature_params.UINameID = ui_name_id
            record.Feature.FeatureParams = feature_params
        added_records.append(record)
        tracked_records.append(record)

    old_records = list(target_table.FeatureList.FeatureRecord)
    old_id_by_idx = {idx: id(rec) for idx, rec in enumerate(old_records)}

    new_records = old_records + added_records
    new_records.sort(key=lambda rec: rec.FeatureTag)

    target_table.FeatureList.FeatureRecord = new_records
    target_table.FeatureList.FeatureCount = len(new_records)

    idx_by_obj_id = {id(rec): idx for idx, rec in enumerate(new_records)}
    tracked_indices = [idx_by_obj_id[id(rec)] for rec in tracked_records]

    def update_langsys(langsys) -> None:
        remapped = [idx_by_obj_id[old_id_by_idx[old_idx]] for old_idx in langsys.FeatureIndex]
        for feature_idx in tracked_indices:
            if feature_idx not in remapped:
                remapped.append(feature_idx)
        remapped.sort()
        langsys.FeatureIndex = remapped
        langsys.FeatureCount = len(remapped)

    for script_rec in target_table.ScriptList.ScriptRecord:
        if script_rec.Script.DefaultLangSys is not None:
            update_langsys(script_rec.Script.DefaultLangSys)
        for lang_rec in script_rec.Script.LangSysRecord:
            update_langsys(lang_rec.LangSys)

    return base_lookup_index, len(new_lookups)


def merge_features(
    font: TTFont,
    source_ttf: Path,
    fea_code: str,
    ui_ids: dict[str, int],
) -> dict[str, tuple[int, int]]:
    temp_font = TTFont(source_ttf)
    addOpenTypeFeaturesFromString(temp_font, fea_code, tables=["GSUB", "GPOS"])

    gsub_stats = merge_ot_table(
        font["GSUB"].table,
        temp_font["GSUB"].table,
        extend_tags=("ss01",),
        add_tags={
            SS02_TAG: ui_ids[SS02_TAG],
            SS03_TAG: ui_ids[SS03_TAG],
            SS04_TAG: ui_ids[SS04_TAG],
            SS05_TAG: ui_ids[SS05_TAG],
            SS06_TAG: ui_ids[SS06_TAG],
        },
    )
    gpos_stats = merge_ot_table(
        font["GPOS"].table,
        temp_font["GPOS"].table,
        extend_tags=(),
        add_tags={
            SS04_TAG: ui_ids[SS04_TAG],
            SS05_TAG: ui_ids[SS05_TAG],
            SS06_TAG: ui_ids[SS06_TAG],
        },
    )
    return {"gsub": gsub_stats, "gpos": gpos_stats}


def _make_region_axis(start: float, peak: float, end: float) -> otTables.VarRegionAxis:
    axis = otTables.VarRegionAxis()
    axis.StartCoord = start
    axis.PeakCoord = peak
    axis.EndCoord = end
    return axis


def _pad_varstore_for_new_axis(varstore) -> None:
    varstore.VarRegionList.RegionAxisCount += 1
    for region in varstore.VarRegionList.Region:
        region.VarRegionAxis.append(_make_region_axis(0.0, 0.0, 0.0))


def add_gapw_variable_axis(font: TTFont, add_gap_lookup_idx: int, gapw_name_id: int) -> int:
    # Decompile gvar before appending the second axis to fvar.
    gvar = font["gvar"] if "gvar" in font else None

    # 1. fvar: register GAPW axis and extend named instances with its default.
    fvar = font["fvar"]
    gap_axis = _f_v_a_r.Axis()
    gap_axis.axisTag = GAPW_TAG
    gap_axis.minValue = GAPW_MIN
    gap_axis.defaultValue = GAPW_DEFAULT
    gap_axis.maxValue = GAPW_MAX
    gap_axis.flags = 0
    gap_axis.axisNameID = gapw_name_id
    fvar.axes.append(gap_axis)
    for inst in fvar.instances:
        inst.coordinates[GAPW_TAG] = GAPW_DEFAULT

    # 2. avar, STAT, gvar, HVAR: align axis count across all variation tables.
    if "avar" in font:
        font["avar"].segments[GAPW_TAG] = {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}

    if "STAT" in font:
        stat = font["STAT"].table
        axis_rec = otTables.AxisRecord()
        axis_rec.AxisTag = GAPW_TAG
        axis_rec.AxisNameID = gapw_name_id
        axis_rec.AxisOrdering = stat.DesignAxisCount
        stat.DesignAxisRecord.Axis.append(axis_rec)
        stat.DesignAxisCount = len(stat.DesignAxisRecord.Axis)

    if gvar is not None:
        gvar.axisCount = len(fvar.axes)

    if "HVAR" in font:
        _pad_varstore_for_new_axis(font["HVAR"].table.VarStore)

    # 3. GDEF.VarStore: add regions for GAPW (-1 -> 0, +1 -> max) and delta item.
    gdef_vs = font["GDEF"].table.VarStore
    _pad_varstore_for_new_axis(gdef_vs)

    neg_region = otTables.VarRegion()
    neg_region.VarRegionAxis = [
        _make_region_axis(0.0, 0.0, 0.0),
        _make_region_axis(-1.0, -1.0, 0.0),
    ]
    pos_region = otTables.VarRegion()
    pos_region.VarRegionAxis = [
        _make_region_axis(0.0, 0.0, 0.0),
        _make_region_axis(0.0, 1.0, 1.0),
    ]
    neg_idx = len(gdef_vs.VarRegionList.Region)
    pos_idx = neg_idx + 1
    gdef_vs.VarRegionList.Region.extend([neg_region, pos_region])
    gdef_vs.VarRegionList.RegionCount = len(gdef_vs.VarRegionList.Region)

    var_data = otTables.VarData()
    var_data.VarRegionIndex = [neg_idx, pos_idx]
    var_data.VarRegionCount = 2
    var_data.NumShorts = 2
    var_data.Item = [[int(GAPW_MIN - GAPW_DEFAULT), int(GAPW_MAX - GAPW_DEFAULT)]]
    var_data.ItemCount = 1

    outer_idx = len(gdef_vs.VarData)
    gdef_vs.VarData.append(var_data)
    gdef_vs.VarDataCount = len(gdef_vs.VarData)

    # 4. GPOS SinglePos (add_group_gap): bind XAdvDevice VariationIndex.
    gap_lookup = font["GPOS"].table.LookupList.Lookup[add_gap_lookup_idx]
    subtable = gap_lookup.SubTable[0]
    if subtable.Format != 1:
        raise RuntimeError(f"Expected SinglePos Format 1 for add_group_gap, got {subtable.Format}")

    dev = otTables.Device()
    dev.DeltaFormat = 0x8000
    dev.StartSize = outer_idx
    dev.EndSize = 0
    subtable.Value.XAdvDevice = dev
    subtable.ValueFormat |= 0x0040  # XAdvDevice
    return outer_idx


def build_variant(variant: FontVariant) -> dict:
    font = TTFont(variant.source_ttf)
    latin_digits, farsi_digits = collect_digit_groups(font)
    letter_glyphs = collect_letter_glyphs(font, set(latin_digits) | set(farsi_digits))
    fea_code = build_feature_code(font, latin_digits, farsi_digits, letter_glyphs)

    base_ui_id = next_available_name_id(font, start=256)
    ui_ids = {
        SS02_TAG: base_ui_id,
        SS03_TAG: base_ui_id + 1,
        SS04_TAG: base_ui_id + 2,
        SS05_TAG: base_ui_id + 3,
        SS06_TAG: base_ui_id + 4,
    }
    gapw_name_id = base_ui_id + 5
    ui_names = {
        ui_ids[SS02_TAG]: SS02_UI_NAME,
        ui_ids[SS03_TAG]: SS03_UI_NAME,
        ui_ids[SS04_TAG]: SS04_UI_NAME,
        ui_ids[SS05_TAG]: SS05_UI_NAME,
        ui_ids[SS06_TAG]: SS06_UI_NAME,
        gapw_name_id: GAPW_UI_NAME,
    }
    update_name_table(font, variant, ui_names)
    stats = merge_features(font, variant.source_ttf, fea_code, ui_ids)
    gsub_base, gsub_added = stats["gsub"]
    gpos_base, gpos_added = stats["gpos"]
    gapw_var_outer_idx = add_gapw_variable_axis(font, gpos_base, gapw_name_id)

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    output_ttf = DIST_DIR / f"{variant.output_stem}.ttf"
    output_woff2 = DIST_DIR / f"{variant.output_stem}.woff2"
    output_woff = DIST_DIR / f"{variant.output_stem}.woff"

    font.save(output_ttf)
    compress_woff2(str(output_ttf), str(output_woff2))

    woff_font = TTFont(output_ttf)
    woff_font.flavor = "woff"
    woff_font.save(output_woff)

    def lookup_indices(table, tag: str) -> list[int]:
        return list(
            next(
                fr.Feature.LookupListIndex
                for fr in table.FeatureList.FeatureRecord
                if fr.FeatureTag == tag
            )
        )

    report = {
        "family_name": variant.family_name,
        "source_font": variant.source_ttf.relative_to(REPO_DIR).as_posix(),
        "source_sha256": sha256(variant.source_ttf),
        "output_font": output_ttf.relative_to(REPO_DIR).as_posix(),
        "output_sha256": sha256(output_ttf),
        "output_size_bytes": output_ttf.stat().st_size,
        "output_woff2": output_woff2.relative_to(REPO_DIR).as_posix(),
        "output_woff2_sha256": sha256(output_woff2),
        "output_woff2_size_bytes": output_woff2.stat().st_size,
        "output_woff": output_woff.relative_to(REPO_DIR).as_posix(),
        "output_woff_sha256": sha256(output_woff),
        "output_woff_size_bytes": output_woff.stat().st_size,
        "ss01_lookups": lookup_indices(font["GSUB"].table, "ss01"),
        "ss02_tag": SS02_TAG,
        "ss02_ui_name": SS02_UI_NAME,
        "ss02_ui_name_id": ui_ids[SS02_TAG],
        "ss02_lookups": lookup_indices(font["GSUB"].table, SS02_TAG),
        "ss03_tag": SS03_TAG,
        "ss03_ui_name": SS03_UI_NAME,
        "ss03_ui_name_id": ui_ids[SS03_TAG],
        "ss03_lookups": lookup_indices(font["GSUB"].table, SS03_TAG),
        "ss04_tag": SS04_TAG,
        "ss04_ui_name": SS04_UI_NAME,
        "ss04_ui_name_id": ui_ids[SS04_TAG],
        "ss04_gsub_lookups": lookup_indices(font["GSUB"].table, SS04_TAG),
        "ss04_gpos_lookups": lookup_indices(font["GPOS"].table, SS04_TAG),
        "ss05_tag": SS05_TAG,
        "ss05_ui_name": SS05_UI_NAME,
        "ss05_ui_name_id": ui_ids[SS05_TAG],
        "ss05_gsub_lookups": lookup_indices(font["GSUB"].table, SS05_TAG),
        "ss05_gpos_lookups": lookup_indices(font["GPOS"].table, SS05_TAG),
        "ss06_tag": SS06_TAG,
        "ss06_ui_name": SS06_UI_NAME,
        "ss06_ui_name_id": ui_ids[SS06_TAG],
        "ss06_gsub_lookups": lookup_indices(font["GSUB"].table, SS06_TAG),
        "ss06_gpos_lookups": lookup_indices(font["GPOS"].table, SS06_TAG),
        "group_gap_width": GROUP_GAP_WIDTH,
        "gapw_axis": {
            "tag": GAPW_TAG,
            "name": GAPW_UI_NAME,
            "name_id": gapw_name_id,
            "min": GAPW_MIN,
            "default": GAPW_DEFAULT,
            "max": GAPW_MAX,
            "gdef_var_outer_index": gapw_var_outer_idx,
        },
        "max_integer_digits_supported": MAX_LOOKAHEAD_DIGITS + 3,
        "max_fractional_digits_ignored": MAX_FRAC_DIGITS,
        "letter_blocker_glyph_count": len(letter_glyphs),
        "latin_digit_glyphs": latin_digits,
        "farsi_arabic_digit_glyphs": farsi_digits,
        "added_gsub_lookup_start_index": gsub_base,
        "added_gsub_lookup_count": gsub_added,
        "total_gsub_lookups": len(font["GSUB"].table.LookupList.Lookup),
        "added_gpos_lookup_start_index": gpos_base,
        "added_gpos_lookup_count": gpos_added,
        "total_gpos_lookups": len(font["GPOS"].table.LookupList.Lookup),
    }
    print(f"[{variant.key}] Built {output_ttf.name} ({output_ttf.stat().st_size} bytes)")
    print(f"[{variant.key}] Built {output_woff2.name} ({output_woff2.stat().st_size} bytes)")
    print(f"[{variant.key}] Built {output_woff.name} ({output_woff.stat().st_size} bytes)")
    print(
        f"[{variant.key}] GSUB +{gsub_added} (from {gsub_base}), GPOS +{gpos_added} (from {gpos_base}); "
        f"ss01={report['ss01_lookups']}, ss02={report['ss02_lookups']}, "
        f"ss03={report['ss03_lookups']}, "
        f"ss04(GPOS={report['ss04_gpos_lookups']}), "
        f"ss05(GPOS={report['ss05_gpos_lookups']}), "
        f"ss06(GPOS={report['ss06_gpos_lookups']})"
    )
    return report


def build() -> None:
    variants_report = {variant.key: build_variant(variant) for variant in VARIANTS}
    full_report = {
        "fonttools_version": fontTools.__version__,
        "variants": variants_report,
    }
    REPORT_FILE.write_text(json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    build()
