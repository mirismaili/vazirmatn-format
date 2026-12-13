from __future__ import annotations

import io
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from build import DIST_DIR, GAPW_DEFAULT, GAPW_MAX, GAPW_MIN, GAPW_TAG, GROUP_GAP_WIDTH, VARIANTS, FontVariant

GLYPH_TO_CHAR = {
    **{
        name: str(i)
        for i, name in enumerate(
            ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        )
    },
    **{
        f"{name}.tnum": str(i)
        for i, name in enumerate(
            ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        )
    },
    "six.pnum": "6",
    "eight.pnum": "8",
    **{
        f"{name}.onum": str(i)
        for i, name in enumerate(
            ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        )
    },
    **{f"uni06F{i}": chr(0x06F0 + i) for i in range(10)},
    **{f"uni06F{i}.tnum": chr(0x06F0 + i) for i in range(10)},
    "uni06F4.locl": "\u06F4",
    "uni06F4.locl.tnum": "\u06F4",
    "uni06F7.locl": "\u06F7",
    "uni06F7.locl.tnum": "\u06F7",
    **{f"uni066{i}": chr(0x0660 + i) for i in range(10)},
    **{f"uni066{i}.tnum": chr(0x0660 + i) for i in range(10)},
    "comma": ",",
    "period": ".",
    "uni066B": "\u066B",
    "uni066C": "\u066C",
    "hyphen": "-",
    "plus": "+",
    "dollar": "$",
    "percent": "%",
    "space": " ",
    "parenleft": "(",
    "parenright": ")",
    "H": "H",
    "e": "e",
    "l": "l",
    "o": "o",
    "w": "w",
    "r": "r",
    "d": "d",
    "v": "v",
    "f": "f",
    "i": "i",
    "P": "P",
    "c": "c",
    "fi": "fi",
    "colon": ":",
}


def shape_text(
    font: hb.Font,
    text: str,
    features: dict[str, bool] | None = None,
    direction: str = "ltr",
    script: str | None = None,
    language: str | None = None,
) -> tuple[list[str], list[tuple[int, int, int, int]]]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    buf.direction = direction
    if script is not None:
        buf.script = script
    if language is not None:
        buf.language = language
    hb.shape(font, buf, features or {})
    glyphs = [font.glyph_to_string(info.codepoint) for info in buf.glyph_infos]
    positions = [
        (pos.x_advance, pos.y_advance, pos.x_offset, pos.y_offset)
        for pos in buf.glyph_positions
    ]
    return glyphs, positions


def decode_glyphs(glyphs: list[str]) -> str:
    return "".join(GLYPH_TO_CHAR[g] for g in glyphs)


def expected_grouped(num_str: str, sep: str) -> str:
    out = []
    for idx, ch in enumerate(reversed(num_str)):
        if idx > 0 and idx % 3 == 0:
            out.append(sep)
        out.append(ch)
    return "".join(reversed(out))


def verify_tables(ttf_path: Path, expected_family: str) -> None:
    font = TTFont(ttf_path)
    family_name = font["name"].getName(1, 3, 1, 0x0409).toUnicode()
    assert family_name == expected_family, f"Expected family {expected_family!r}, got {family_name!r}"

    expected_ui = {
        "ss02": (267, "Thousands Separator"),
        "ss03": (268, "Farsi Numeric Punctuation"),
        "ss04": (269, "Phone Number"),
        "ss05": (270, "Card Number"),
        "ss06": (271, "IBAN Number"),
    }

    for table_tag, required_tags in (
        ("GSUB", ("ss01", "ss02", "ss03", "ss04", "ss05", "ss06")),
        ("GPOS", ("ss04", "ss05", "ss06")),
    ):
        table = font[table_tag].table
        tags = [fr.FeatureTag for fr in table.FeatureList.FeatureRecord]
        assert tags == sorted(tags), f"{table_tag} FeatureList is not sorted: {tags}"
        for tag in required_tags:
            assert tag in tags, f"{tag} missing from {table_tag}"
            if tag in expected_ui:
                recs = [fr for fr in table.FeatureList.FeatureRecord if fr.FeatureTag == tag]
                assert len(recs) == 1
                fp = recs[0].Feature.FeatureParams
                exp_id, exp_name = expected_ui[tag]
                assert fp is not None and fp.UINameID == exp_id
                ui_name = font["name"].getName(fp.UINameID, 3, 1, 0x0409).toUnicode()
                assert ui_name == exp_name, f"Unexpected {table_tag}/{tag} UI name: {ui_name!r}"

        for sr in table.ScriptList.ScriptRecord:
            dls = sr.Script.DefaultLangSys
            assert dls is not None
            for tag in required_tags:
                assert any(
                    table.FeatureList.FeatureRecord[i].FeatureTag == tag for i in dls.FeatureIndex
                ), f"{table_tag} {tag} missing from {sr.ScriptTag} DefaultLangSys"
                for lr in sr.Script.LangSysRecord:
                    assert any(
                        table.FeatureList.FeatureRecord[i].FeatureTag == tag
                        for i in lr.LangSys.FeatureIndex
                    ), f"{table_tag} {tag} missing from {sr.ScriptTag}/{lr.LangSysTag}"
    print("[PASS] OpenType table structure & FeatureParams (GSUB + GPOS)")


def verify_default_identical(orig_face: hb.Face, new_face: hb.Face) -> None:
    samples = [
        ("1234", "ltr"),
        ("12345", "ltr"),
        ("1234567.8901", "ltr"),
        ("1,234.56", "ltr"),
        ("۱۲۳۴", "ltr"),
        ("۱۲۳۴۵", "ltr"),
        ("۱۲۳۴۵۶۷٫۸۹۰۱", "ltr"),
        ("سلام ۱۲۳۴۵ خوبی", "rtl"),
        ("Hello, world! 123456", "ltr"),
    ]
    for wght in range(100, 1000, 100):
        f_orig = hb.Font(orig_face)
        f_new = hb.Font(new_face)
        f_orig.set_variations({"wght": wght})
        f_new.set_variations({"wght": wght})
        for text, direction in samples:
            g1, p1 = shape_text(f_orig, text, {}, direction=direction)
            g2, p2 = shape_text(f_new, text, {}, direction=direction)
            assert g1 == g2 and p1 == p2, (
                f"Default shaping mismatch at wght={wght} for {text!r}: {g1} vs {g2}"
            )
    print("[PASS] Default shaping (ss01/ss02 OFF) matches original across all weights 100..900")


def verify_ss01_punctuation(new_face: hb.Face) -> None:
    for wght in [100, 400, 700, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        # ss01 alone: converts digits AND contextual decimal (.) -> ٫ AND thousands (,) -> ٬
        ss01_only_cases = [
            ("1234.56", "۱۲۳۴٫۵۶", "Arab"),
            ("1234.56", "۱۲۳۴٫۵۶", "Latn"),
            ("0.5", "۰٫۵", "Arab"),
            (".56", "٫۵۶", "Arab"),
            ("-.56", "-٫۵۶", "Arab"),
            ("(.56)", "(٫۵۶)", "Arab"),
            ("1,234", "۱٬۲۳۴", "Arab"),
            ("12,345,678.90", "۱۲٬۳۴۵٬۶۷۸٫۹۰", "Arab"),
            ("1,234.56", "۱٬۲۳۴٫۵۶", "Latn"),
            ("۱۲۳۴.۵۶", "۱۲۳۴٫۵۶", "Arab"),
            ("۱,۲۳۴.۵۶", "۱٬۲۳۴٫۵۶", "Arab"),
            ("12.34, 56.78", "۱۲٫۳۴, ۵۶٫۷۸", "Latn"),
            # Preserve normal English punctuation, lists, versions, IPs, filenames, ellipses
            ("Hello, world.", "Hello, world.", "Latn"),
            ("Price: 1234.", "Price: ۱۲۳۴.", "Latn"),
            ("Price: 1.2.", "Price: ۱٫۲.", "Latn"),
            ("1, 2, 3", "۱, ۲, ۳", "Latn"),
            ("1,2,3", "۱,۲,۳", "Latn"),
            ("1.2.3", "۱.۲.۳", "Latn"),
            ("v1.2.3", "v۱.۲.۳", "Latn"),
            ("192.168.1.1", "۱۹۲.۱۶۸.۱.۱", "Latn"),
            ("file.5", "file.۵", "Latn"),
            ("fi.5", "fi.۵", "Latn"),
            ("Hello...5", "Hello...۵", "Latn"),
            ("12.34...", "۱۲٫۳۴...", "Latn"),
        ]
        for text, expected, script in ss01_only_cases:
            glyphs, _ = shape_text(font, text, {"ss01": True}, direction="ltr", script=script)
            got = decode_glyphs(glyphs)
            assert got == expected, f"ss01 {text!r} wght={wght}: expected {expected!r}, got {got!r}"

        # ss01 + tnum
        g_tnum, _ = shape_text(font, "1,234.56", {"ss01": True, "tnum": True}, direction="ltr", script="Arab")
        assert g_tnum == [
            "uni06F1.tnum", "uni066C", "uni06F2.tnum", "uni06F3.tnum", "uni06F4.tnum",
            "uni066B", "uni06F5.tnum", "uni06F6.tnum",
        ], g_tnum

        # ss01 + ss02 combined
        combo_cases = [
            ("1234", "۱٬۲۳۴", "Arab"),
            ("12345", "۱۲٬۳۴۵", "Arab"),
            ("1234.5678", "۱٬۲۳۴٫۵۶۷۸", "Arab"),
            ("1234567.890123", "۱٬۲۳۴٬۵۶۷٫۸۹۰۱۲۳", "Latn"),
            ("1,234.56", "۱٬۲۳۴٫۵۶", "Arab"),
            ("۱۲۳۴۵.۶۷۸۹", "۱۲٬۳۴۵٫۶۷۸۹", "Arab"),
            ("-1234567.89", "-۱٬۲۳۴٬۵۶۷٫۸۹", "Arab"),
            ("192.168.1.1", "۱۹۲.۱۶۸.۱.۱", "Latn"),
            ("1234.", "۱٬۲۳۴.", "Latn"),
        ]
        for text, expected, script in combo_cases:
            glyphs, _ = shape_text(
                font, text, {"ss01": True, "ss02": True}, direction="ltr", script=script
            )
            got = decode_glyphs(glyphs)
            assert got == expected, f"ss01+ss02 {text!r} wght={wght}: expected {expected!r}, got {got!r}"

        # ss01 + tnum + ss02
        g_all, _ = shape_text(
            font, "12345.67", {"ss01": True, "tnum": True, "ss02": True}, direction="ltr", script="Arab"
        )
        assert g_all == [
            "uni06F1.tnum", "uni06F2.tnum", "uni066C", "uni06F3.tnum", "uni06F4.tnum",
            "uni06F5.tnum", "uni066B", "uni06F6.tnum", "uni06F7.tnum",
        ], g_all

        # RTL Persian sentence with ss01 + ss02 and English numbers inside
        g_rtl_mixed, _ = shape_text(
            font, "قیمت: 12345.67 تومان", {"ss01": True, "ss02": True}, direction="rtl", script="Arab"
        )
        assert "uni066C" in g_rtl_mixed and "uni066B" in g_rtl_mixed, g_rtl_mixed

    print("[PASS] ss01 Persian decimal/thousands punctuation & ss01+ss02 combos")


def verify_ss02_cases(new_face: hb.Face) -> None:
    for wght in [100, 400, 700, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        # Exhaustive length test 1..39 for Latin and Persian digits
        for length in range(1, 40):
            lat_in = "".join(str((i % 9) + 1) for i in range(length))
            g_lat, _ = shape_text(font, lat_in, {"ss02": True}, direction="ltr", script="Latn")
            assert decode_glyphs(g_lat) == expected_grouped(lat_in, ","), (
                f"Latin len={length} wght={wght}: got {decode_glyphs(g_lat)}"
            )

            fa_in = "".join(chr(0x06F0 + (i % 9) + 1) for i in range(length))
            g_fa, _ = shape_text(font, fa_in, {"ss02": True}, direction="ltr", script="Arab")
            assert decode_glyphs(g_fa) == expected_grouped(fa_in, "\u066C"), (
                f"Farsi len={length} wght={wght}: got {decode_glyphs(g_fa)}"
            )

        exact_cases = [
            ("1234.5678901234567890", "1,234.5678901234567890", "Latn"),
            (".56789", ".56789", "Latn"),
            ("0.123456", "0.123456", "Latn"),
            ("-1234567.8901", "-1,234,567.8901", "Latn"),
            ("$1234567", "$1,234,567", "Latn"),
            ("12345%", "12,345%", "Latn"),
            ("1,234.5678", "1,234.5678", "Latn"),
            ("1234,567", "1,234,567", "Latn"),
            ("۱۲۳۴٫۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹۰", "۱٬۲۳۴٫۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹۰", "Arab"),
            ("۱۲۳۴.۵۶۷۸۹", "۱٬۲۳۴.۵۶۷۸۹", "Arab"),
            ("٫۵۶۷۸۹", "٫۵۶۷۸۹", "Arab"),
            ("۱۲٬۳۴۵٫۶۷۸۹", "۱۲٬۳۴۵٫۶۷۸۹", "Arab"),
            ("١٢٣٤٥٦٧", "١٬٢٣٤٬٥٦٧", "Arab"),
            ("١٢٣٤٥٦٧٫٨٩٠١", "١٬٢٣٤٬٥٦٧٫٨٩٠١", "Arab"),
        ]
        for text, expected, script in exact_cases:
            glyphs, _ = shape_text(font, text, {"ss02": True}, direction="ltr", script=script)
            got = decode_glyphs(glyphs)
            assert got == expected, f"Case {text!r} wght={wght}: expected {expected!r}, got {got!r}"

        g_trk, _ = shape_text(font, "12345", {"ss02": True}, direction="ltr", script="Latn", language="TRK")
        assert decode_glyphs(g_trk) == "12,345"

        g_urd, _ = shape_text(font, "۱۲۳۴۵۶۷", {"ss02": True}, direction="ltr", script="Arab", language="URD")
        assert g_urd == [
            "uni06F1", "uni066C", "uni06F2", "uni06F3", "uni06F4.locl",
            "uni066C", "uni06F5", "uni0666", "uni06F7.locl",
        ], g_urd

        g_frac, _ = shape_text(font, "1234/5678", {"frac": True, "ss02": True}, direction="ltr", script="Latn")
        assert "comma" not in g_frac and "fraction" in g_frac, g_frac

        g_frac_ss01, _ = shape_text(
            font, "1234/5678", {"frac": True, "ss01": True, "ss02": True}, direction="ltr", script="Latn"
        )
        assert "comma" not in g_frac_ss01 and "uni066C" not in g_frac_ss01 and "fraction" in g_frac_ss01, g_frac_ss01

        g_onum, _ = shape_text(font, "12345", {"onum": True, "ss02": True}, direction="ltr", script="Latn")
        assert decode_glyphs(g_onum) == "12,345" and g_onum[2] == "comma", g_onum

    print("[PASS] ss02 grouping across lengths 1..39, decimals, scripts, weights, and feature combos")


def verify_webfont_roundtrip(ttf_face: hb.Face, webfont_path: Path, expected_flavor: str) -> None:
    wf = TTFont(webfont_path)
    assert wf.flavor == expected_flavor, f"Expected flavor {expected_flavor!r}, got {wf.flavor!r}"
    wf.flavor = None
    buf = io.BytesIO()
    wf.save(buf)
    wf_face = hb.Face(hb.Blob(buf.getvalue()))

    samples = [
        ("1234567.89", {"ss02": True}, "Latn"),
        ("1234567.89", {"ss01": True}, "Arab"),
        ("1234567.89", {"ss01": True, "ss02": True}, "Arab"),
        ("1234.5678", {"ss02": True, "ss03": True}, "Latn"),
        ("09123456789", {"ss04": True}, "Latn"),
        ("+989123456789", {"ss01": True, "ss04": True}, "Arab"),
        ("1234567890123456", {"ss01": True, "ss05": True}, "Arab"),
        ("IR123456789012345678901234", {"ss01": True, "ss06": True}, "Latn"),
        ("۱۲۳۴۵۶۷٫۸۹", {"ss02": True}, "Arab"),
    ]
    for wght in [100, 400, 900]:
        f_ttf = hb.Font(ttf_face)
        f_wf = hb.Font(wf_face)
        f_ttf.set_variations({"wght": wght})
        f_wf.set_variations({"wght": wght})
        for text, feats, script in samples:
            g1, p1 = shape_text(f_ttf, text, feats, direction="ltr", script=script)
            g2, p2 = shape_text(f_wf, text, feats, direction="ltr", script=script)
            assert g1 == g2 and p1 == p2, (
                f"{webfont_path.name} mismatch at wght={wght} {feats} {text!r}: {g1} vs {g2}"
            )
    print(f"[PASS] {webfont_path.name} round-trip shaping matches TTF")


def measure_gpos_gap_indices(
    font: hb.Font,
    text: str,
    feats: dict[str, bool],
    feature_tag: str,
    script: str,
    expected_gap_width: int = GROUP_GAP_WIDTH,
) -> list[int]:
    base_feats = {k: v for k, v in feats.items() if k != feature_tag}
    g_base, p_base = shape_text(font, text, base_feats, direction="ltr", script=script)
    g_feat, p_feat = shape_text(font, text, feats, direction="ltr", script=script)
    assert g_base == g_feat, f"{feature_tag} should not alter GSUB glyphs for {text!r}: {g_base} vs {g_feat}"
    gaps = []
    for idx, (pb, pf) in enumerate(zip(p_base, p_feat)):
        diff = pf[0] - pb[0]
        if expected_gap_width > 0 and diff == expected_gap_width:
            gaps.append(idx)
        elif expected_gap_width == 0:
            assert diff == 0, f"Expected 0 gap delta at GAPW=0, got {diff} at {idx} for {text!r}"
        else:
            assert diff == 0, f"Unexpected x_advance delta {diff} at {idx} for {text!r}"
    return gaps


def verify_ss03_unconditional(new_face: hb.Face) -> None:
    for wght in [100, 400, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        ss03_cases = [
            ("1234.56", "1234٫56", {"ss03": True}, "Latn"),
            ("1,234.56", "1٬234٫56", {"ss03": True}, "Latn"),
            ("Hello, world.", "Hello٬ world٫", {"ss03": True}, "Latn"),
            ("192.168.1.1", "192٫168٫1٫1", {"ss03": True}, "Latn"),
            ("1, 2, 3", "1٬ 2٬ 3", {"ss03": True}, "Latn"),
            ("1234.5678", "1٬234٫5678", {"ss02": True, "ss03": True}, "Latn"),
            ("1234,567", "1٬234٬567", {"ss02": True, "ss03": True}, "Latn"),
            ("1234.5678", "۱٬۲۳۴٫۵۶۷۸", {"ss01": True, "ss02": True, "ss03": True}, "Arab"),
            ("192.168.1.1", "۱۹۲٫۱۶۸٫۱٫۱", {"ss01": True, "ss03": True}, "Arab"),
        ]
        for text, expected, feats, script in ss03_cases:
            glyphs, _ = shape_text(font, text, feats, direction="ltr", script=script)
            got = decode_glyphs(glyphs)
            assert got == expected, f"ss03 {text!r} {feats} wght={wght}: expected {expected!r}, got {got!r}"
    print("[PASS] ss03 unconditional period/comma conversion & ss02/ss01 combos")


def verify_ss04_phone(new_face: hb.Face) -> None:
    for wght in [100, 400, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        cases = [
            ("09", [], {"ss04": True}, "Latn"),
            ("091", [], {"ss04": True}, "Latn"),
            ("0912", [], {"ss04": True}, "Latn"),
            ("09123", [3], {"ss04": True}, "Latn"),
            ("091234", [3], {"ss04": True}, "Latn"),
            ("0912345", [3], {"ss04": True}, "Latn"),
            ("09123456", [3, 6], {"ss04": True}, "Latn"),
            ("091234567", [3, 6], {"ss04": True}, "Latn"),
            ("0912345678", [3, 6, 8], {"ss04": True}, "Latn"),
            ("09123456789", [3, 6, 8], {"ss04": True}, "Latn"),
            ("091234567890", [], {"ss04": True}, "Latn"),
            ("09091234567", [3, 6, 8], {"ss04": True}, "Latn"),
            ("02188776655", [], {"ss04": True}, "Latn"),
            ("01234567890", [], {"ss04": True}, "Latn"),
            ("10912345678", [], {"ss04": True}, "Latn"),
            ("+98", [], {"ss04": True}, "Latn"),
            ("+981", [2], {"ss04": True}, "Latn"),
            ("+98123", [2], {"ss04": True}, "Latn"),
            ("+981234", [2, 5], {"ss04": True}, "Latn"),
            ("+981234567", [2, 5, 8], {"ss04": True}, "Latn"),
            ("+981234567890", [2, 5, 8, 10], {"ss04": True}, "Latn"),
            ("+989123456789", [2, 5, 8, 10], {"ss04": True}, "Latn"),
            ("+9891234567890", [], {"ss04": True}, "Latn"),
            ("+980912345678", [2, 5, 8, 10], {"ss04": True}, "Latn"),
            ("1+989123456789", [], {"ss04": True}, "Latn"),
            ("+1234567890", [], {"ss04": True}, "Latn"),
            ("۰۹۱۲۳۴۵۶۷۸۹", [3, 6, 8], {"ss04": True}, "Arab"),
            ("۰۹۱۲۳۴۵۶۷۸۹۰", [], {"ss04": True}, "Arab"),
            ("+۹۸۹۱۲۳۴۵۶۷۸۹", [2, 5, 8, 10], {"ss04": True}, "Arab"),
            ("09123456789", [3, 6, 8], {"ss01": True, "ss04": True}, "Arab"),
            ("09123456789", [3, 6, 8], {"ss01": True, "tnum": True, "ss04": True}, "Arab"),
            ("+989123456789", [2, 5, 8, 10], {"ss01": True, "ss04": True}, "Arab"),
        ]
        for text, expected_gaps, feats, script in cases:
            got_gaps = measure_gpos_gap_indices(font, text, feats, "ss04", script)
            assert got_gaps == expected_gaps, (
                f"ss04 {text!r} {feats} wght={wght}: expected gaps {expected_gaps}, got {got_gaps}"
            )
    print("[PASS] ss04 GPOS phone number spacing (09 & +98, 11/12-digit limits, ss01/tnum combos)")


def verify_ss05_card(new_face: hb.Face) -> None:
    for wght in [100, 400, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        cases = [
            ("1", [], {"ss05": True}, "Latn"),
            ("1234", [], {"ss05": True}, "Latn"),
            ("12345", [3], {"ss05": True}, "Latn"),
            ("12345678", [3], {"ss05": True}, "Latn"),
            ("123456789", [3, 7], {"ss05": True}, "Latn"),
            ("123456789012", [3, 7], {"ss05": True}, "Latn"),
            ("1234567890123", [3, 7, 11], {"ss05": True}, "Latn"),
            ("1234567890123456", [3, 7, 11], {"ss05": True}, "Latn"),
            ("12345678901234567", [], {"ss05": True}, "Latn"),
            ("۱۲۳۴۵", [3], {"ss05": True}, "Arab"),
            ("۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶", [3, 7, 11], {"ss05": True}, "Arab"),
            ("۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷", [], {"ss05": True}, "Arab"),
            ("1234567890123456", [3, 7, 11], {"ss01": True, "ss05": True}, "Arab"),
            ("1234567890123456", [3, 7, 11], {"ss01": True, "tnum": True, "ss05": True}, "Arab"),
        ]
        for text, expected_gaps, feats, script in cases:
            got_gaps = measure_gpos_gap_indices(font, text, feats, "ss05", script)
            assert got_gaps == expected_gaps, (
                f"ss05 {text!r} {feats} wght={wght}: expected gaps {expected_gaps}, got {got_gaps}"
            )
    print("[PASS] ss05 GPOS 16-digit card spacing (5..16 digits, 17+ unformatted, ss01/tnum combos)")


def verify_ss06_iban(new_face: hb.Face) -> None:
    for wght in [100, 400, 900]:
        font = hb.Font(new_face)
        font.set_variations({"wght": wght})

        cases = [
            ("12", [], {"ss06": True}, "Latn"),
            ("123", [1], {"ss06": True}, "Latn"),
            ("123456", [1], {"ss06": True}, "Latn"),
            ("1234567", [1, 5], {"ss06": True}, "Latn"),
            ("1234567890", [1, 5], {"ss06": True}, "Latn"),
            ("12345678901", [1, 5, 9], {"ss06": True}, "Latn"),
            ("123456789012345678901234", [1, 5, 9, 13, 17, 21], {"ss06": True}, "Latn"),
            ("1234567890123456789012345", [], {"ss06": True}, "Latn"),
            ("IR12", [], {"ss06": True}, "Latn"),
            ("IR123", [3], {"ss06": True}, "Latn"),
            ("IR1234567", [3, 7], {"ss06": True}, "Latn"),
            ("IR123456789012345678901234", [3, 7, 11, 15, 19, 23], {"ss06": True}, "Latn"),
            ("ir123456789012345678901234", [3, 7, 11, 15, 19, 23], {"ss06": True}, "Latn"),
            ("IR1234567890123456789012345", [], {"ss06": True}, "Latn"),
            ("۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴", [1, 5, 9, 13, 17, 21], {"ss06": True}, "Arab"),
            ("۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵", [], {"ss06": True}, "Arab"),
            ("IR۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴", [3, 7, 11, 15, 19, 23], {"ss06": True}, "Latn"),
            ("IR123456789012345678901234", [3, 7, 11, 15, 19, 23], {"ss01": True, "ss06": True}, "Latn"),
            ("IR123456789012345678901234", [3, 7, 11, 15, 19, 23], {"ss01": True, "tnum": True, "ss06": True}, "Latn"),
        ]
        for text, expected_gaps, feats, script in cases:
            got_gaps = measure_gpos_gap_indices(font, text, feats, "ss06", script)
            assert got_gaps == expected_gaps, (
                f"ss06 {text!r} {feats} wght={wght}: expected gaps {expected_gaps}, got {got_gaps}"
            )
    print("[PASS] ss06 GPOS 24-digit IBAN spacing (with/without IR, 25+ unformatted, ss01/tnum combos)")


def verify_unsafe_to_break(new_face: hb.Face) -> None:
    font = hb.Font(new_face)
    cases = [
        ("12", {"ss02": True}, "Latn"),
        ("123", {"ss02": True}, "Latn"),
        ("۱۲", {"ss02": True}, "Arab"),
        ("۱۲۳", {"ss02": True}, "Arab"),
        ("123", {"ss01": True}, "Arab"),
        ("1234.", {"ss01": True}, "Arab"),
        ("1,23", {"ss01": True}, "Arab"),
        ("123", {"ss01": True, "ss02": True}, "Arab"),
        ("۱۲۳", {"ss01": True, "ss02": True}, "Arab"),
        ("09", {"ss04": True}, "Latn"),
        ("0912", {"ss04": True}, "Latn"),
        ("+98", {"ss04": True}, "Latn"),
        ("+989", {"ss01": True, "ss04": True}, "Arab"),
        ("1234", {"ss05": True}, "Latn"),
        ("۱۲۳۴", {"ss01": True, "ss05": True}, "Arab"),
        ("12", {"ss06": True}, "Latn"),
        ("IR", {"ss06": True}, "Latn"),
        ("IR12", {"ss01": True, "ss06": True}, "Latn"),
    ]
    for text, feats, script in cases:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.direction = "ltr"
        buf.script = script
        hb.shape(font, buf, feats)
        trailing_flags = [int(info.flags & hb.GlyphFlags.UNSAFE_TO_BREAK) for info in buf.glyph_infos[1:]]
        assert all(flag != 0 for flag in trailing_flags), (
            f"Expected UNSAFE_TO_BREAK on trailing glyphs for {text!r} {feats}: "
            f"{[(font.glyph_to_string(i.codepoint), int(i.flags)) for i in buf.glyph_infos]}"
        )
    print("[PASS] UNSAFE_TO_BREAK set across digit runs, phone, card & IBAN prefixes")


def verify_gapw_axis(orig_face: hb.Face, new_face: hb.Face, ttf_path: Path) -> None:
    font_tt = TTFont(ttf_path)
    axes = {ax.axisTag: ax for ax in font_tt["fvar"].axes}
    assert GAPW_TAG in axes, f"Missing {GAPW_TAG} axis in fvar"
    ax = axes[GAPW_TAG]
    assert (ax.minValue, ax.defaultValue, ax.maxValue) == (GAPW_MIN, GAPW_DEFAULT, GAPW_MAX)

    # Check wght interpolation stays identical to original regardless of GAPW.
    for wght in (100, 400, 900):
        f_orig = hb.Font(orig_face)
        f_orig.set_variations({"wght": wght})
        for gapw in (0, 550, 1200):
            f_new = hb.Font(new_face)
            f_new.set_variations({"wght": wght, GAPW_TAG: gapw})
            g1, p1 = shape_text(f_orig, "سلام A 1234", {}, direction="ltr")
            g2, p2 = shape_text(f_new, "سلام A 1234", {}, direction="ltr")
            assert g1 == g2 and p1 == p2, f"GAPW={gapw} altered unformatted glyphs at wght={wght}"

    # Check continuous GAPW interpolation on ss04, ss05, ss06.
    for wght in (100, 400, 900):
        for gapw in (0, 275, 550, 875, 1200):
            font = hb.Font(new_face)
            font.set_variations({"wght": wght, GAPW_TAG: gapw})
            expected_phone = [] if gapw == 0 else [3, 6, 8]
            expected_card = [] if gapw == 0 else [3, 7, 11]
            expected_iban = [] if gapw == 0 else [3, 7, 11, 15, 19, 23]
            assert measure_gpos_gap_indices(font, "09123456789", {"ss04": True}, "ss04", "Latn", gapw) == expected_phone
            assert measure_gpos_gap_indices(font, "1234567890123456", {"ss05": True}, "ss05", "Latn", gapw) == expected_card
            assert measure_gpos_gap_indices(font, "IR123456789012345678901234", {"ss01": True, "ss06": True}, "ss06", "Latn", gapw) == expected_iban
    print("[PASS] GAPW variable axis (0..1200) interpolates GPOS gaps & preserves wght")


def verify_variant(variant: FontVariant) -> None:
    print(f"=== Verifying {variant.key} ({variant.output_stem}) ===")
    new_ttf = DIST_DIR / f"{variant.output_stem}.ttf"
    new_woff2 = DIST_DIR / f"{variant.output_stem}.woff2"
    new_woff = DIST_DIR / f"{variant.output_stem}.woff"

    verify_tables(new_ttf, variant.family_name)
    orig_face = hb.Face(hb.Blob.from_file_path(str(variant.source_ttf)))
    new_face = hb.Face(hb.Blob.from_file_path(str(new_ttf)))
    verify_default_identical(orig_face, new_face)
    verify_ss01_punctuation(new_face)
    verify_ss02_cases(new_face)
    verify_ss03_unconditional(new_face)
    verify_ss04_phone(new_face)
    verify_ss05_card(new_face)
    verify_ss06_iban(new_face)
    verify_unsafe_to_break(new_face)
    verify_gapw_axis(orig_face, new_face, new_ttf)
    verify_webfont_roundtrip(new_face, new_woff2, "woff2")
    verify_webfont_roundtrip(new_face, new_woff, "woff")


def main() -> None:
    for variant in VARIANTS:
        verify_variant(variant)
    print("ALL VERIFICATION CHECKS PASSED")


if __name__ == "__main__":
    main()
