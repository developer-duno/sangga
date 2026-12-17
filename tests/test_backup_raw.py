# -*- coding: utf-8 -*-
"""
scripts/backup_raw.py 1:1 단위 테스트.

공용 설정 파일(conftest.py 등) 없이 이 파일 안에서 import 경로를 직접 해결한다
(tests/test_normalize_floor.py와 동일한 방식).
"""

import json
import ntpath
import os
import sys

import pytest

SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import backup_raw  # noqa: E402
from backup_raw import (  # noqa: E402
    MANIFEST_NAME,
    build_manifest,
    build_robocopy_command,
    check_destination,
    compare_counts,
    free_space_bytes,
    human_size,
    parse_args,
    scan_source,
    sha256_of,
    verify_backup,
)


def _write(path, content=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)


# ── 1. 삭제 전파 금지 (가장 중요한 안전장치) ────────────────────────────────


class TestNoMirrorFlag:
    """robocopy 인자에 /MIR 이 들어가면 안 된다.

    /MIR 은 원본에서 사라진 파일을 백업에서도 지운다. 원본을 실수로 날린 뒤
    백업이 한 번 돌면 재수집 불가능한 과거 분기 zip까지 함께 사라진다.
    "미러링이 더 깔끔하다"는 이유로 되돌리는 것을 막기 위한 회귀 테스트다.
    """

    def test_mirror_flag_is_absent(self):
        cmd = build_robocopy_command("src", "dst", "log.txt")
        assert "/MIR" not in cmd
        assert "/PURGE" not in cmd  # /PURGE 도 대상에서 삭제한다

    def test_recursive_copy_flag_is_present(self):
        cmd = build_robocopy_command("src", "dst", "log.txt")
        assert "/E" in cmd

    def test_retry_is_bounded(self):
        """기본 재시도는 100만 회다. 읽기 실패 하나에 사실상 멈춘 것처럼 보인다."""
        cmd = build_robocopy_command("src", "dst", "log.txt")
        assert "/R:2" in cmd
        assert "/W:5" in cmd

    def test_source_and_dest_order(self):
        cmd = build_robocopy_command("SRC", "DST", "L.log")
        assert cmd[0] == "robocopy"
        assert cmd[1] == "SRC"
        assert cmd[2] == "DST"

    def test_log_path_is_passed(self):
        cmd = build_robocopy_command("src", "dst", r"C:\a\b.log")
        assert r"/LOG:C:\a\b.log" in cmd

    def test_dot_directories_excluded(self):
        """결함 4 — 다른 세션이 .omc를 cwd로 써서 남긴 도구 상태 파일이 원본
        백업에 섞이면 안 된다. 되돌리면(/XD 제거) 이 테스트가 빨간불이 된다."""
        cmd = build_robocopy_command("src", "dst", "log.txt")
        assert "/XD" in cmd
        assert cmd[cmd.index("/XD") + 1] == ".*"

    def test_converted_ledger_folders_excluded(self):
        """👤 2026-12-16 「백업에서 빼기」 — 대장 변환 폴더(판마다 약 20GB)는 원본 zip 에서 다시 만든다.
        /XD 이름 목록 안(다음 / 옵션 전)에 와일드카드 꼴로 있어야 robocopy 가 뺀다."""
        cmd = build_robocopy_command("src", "dst", "log.txt")
        start = cmd.index("/XD") + 1
        end = next(i for i in range(start, len(cmd)) if cmd[i].startswith("/"))
        # 목록 전체를 같음으로 — 「포함」만 보면 원본(`bldrgst_bulk*`)까지 빼는 덧붙임을 못 잡는다(#428 검사 🟡4).
        assert cmd[start:end] == [".*", "bldrgst_bulk_converted*"]


# ── 2. 인자 파싱 ────────────────────────────────────────────────────────────


class TestParseArgs:
    def test_defaults(self):
        opts = parse_args([])
        assert opts["dry_run"] is False
        assert opts["verify"] is False
        assert opts["dest"].endswith("sangga-raw-backup")
        assert opts["source"].endswith(os.path.join("data", "raw"))

    def test_dry_run_flag(self):
        assert parse_args(["--dry-run"])["dry_run"] is True

    def test_verify_flag(self):
        assert parse_args(["--verify"])["verify"] is True

    def test_unknown_arg_raises(self):
        """오타를 조용히 무시하면 '확인만'이 '실제 실행'으로 바뀐다."""
        with pytest.raises(ValueError) as e:
            parse_args(["--dryrun"])
        assert "알 수 없는 인자" in str(e.value)

    def test_help_is_rejected_not_silently_ignored(self):
        with pytest.raises(ValueError):
            parse_args(["--help"])

    def test_value_flag_without_value_raises(self):
        with pytest.raises(ValueError) as e:
            parse_args(["--dest"])
        assert "값이 필요합니다" in str(e.value)

    def test_empty_value_raises(self):
        with pytest.raises(ValueError) as e:
            parse_args(["--dest", "   "])
        assert "비어 있습니다" in str(e.value)

    def test_custom_dest_and_source(self):
        opts = parse_args(["--dest", "E:/bk", "--source", "/tmp/raw"])
        assert opts["dest"] == "E:/bk"
        assert opts["source"] == "/tmp/raw"

    def test_dry_run_with_verify_is_rejected(self):
        """--verify 는 백업본을 읽는 동작이라 --dry-run 과 뜻이 충돌한다."""
        with pytest.raises(ValueError):
            parse_args(["--dry-run", "--verify"])


# ── 3. 원본 조사 ────────────────────────────────────────────────────────────


class TestScanSource:
    def test_lists_files_with_sizes(self, tmp_path):
        _write(str(tmp_path / "a.txt"), b"abc")
        _write(str(tmp_path / "sub" / "b.bin"), b"xxxxx")
        entries = scan_source(str(tmp_path))
        assert entries == [("a.txt", 3), ("sub/b.bin", 5)]

    def test_relative_paths_use_forward_slash(self, tmp_path):
        """매니페스트는 OS에 상관없이 같은 키를 써야 대조가 된다."""
        _write(str(tmp_path / "x" / "y" / "z.txt"))
        entries = scan_source(str(tmp_path))
        assert entries[0][0] == "x/y/z.txt"

    def test_empty_directory(self, tmp_path):
        assert scan_source(str(tmp_path)) == []

    def test_result_is_sorted(self, tmp_path):
        for name in ("c.txt", "a.txt", "b.txt"):
            _write(str(tmp_path / name))
        assert [rel for rel, _ in scan_source(str(tmp_path))] == ["a.txt", "b.txt", "c.txt"]

    def test_dot_directories_are_excluded(self, tmp_path):
        """결함 4 — 다른 세션이 .omc를 cwd로 써서 남긴 도구 상태 파일이 원본
        파일 목록(=매니페스트·1차 대조의 대상)에 섞이면 안 된다. 되돌리면
        (dirnames 가지치기 제거) 이 테스트가 빨간불이 된다."""
        _write(str(tmp_path / "a.txt"), b"real")
        _write(str(tmp_path / ".omc" / "state" / "x.json"), b"tool state")
        entries = scan_source(str(tmp_path))
        assert entries == [("a.txt", 4)]

    def test_dot_directory_at_top_level_is_pruned_before_descending(self, tmp_path):
        """os.walk의 dirnames 가지치기가 실제로 하위 폴더까지 안 내려가게 하는지."""
        _write(str(tmp_path / ".omc" / "state" / "deep" / "y.txt"), b"xx")
        _write(str(tmp_path / "sub" / "b.txt"), b"y")
        entries = scan_source(str(tmp_path))
        assert entries == [("sub/b.txt", 1)]

    def test_converted_ledger_folders_are_excluded(self, tmp_path):
        """👤 2026-12-16 — 변환 폴더(옛 이름·판 붙은 이름 둘 다)는 매니페스트·대조 대상이 아니다.
        원본 zip 폴더(`bldrgst_bulk/<판>`)는 그대로 남아야 한다(다시 받을 수 없는 쪽)."""
        _write(str(tmp_path / "bldrgst_bulk" / "202610" / "title.zip"), b"zip")
        _write(str(tmp_path / "bldrgst_bulk_converted" / "11680" / "title.jsonl"), b"old")
        _write(str(tmp_path / "bldrgst_bulk_converted_202610" / "11680" / "title.jsonl"), b"new")
        entries = scan_source(str(tmp_path))
        assert entries == [("bldrgst_bulk/202610/title.zip", 3)]

    def test_converted_folder_match_ignores_case(self, tmp_path):
        """대문자가 섞인 변환 폴더도 뺀다 — robocopy /XD 와 같이 대소문자 무시(robocopy 쪽은 공식 문서 미확인 · 추정).
        대조: 원본 `bldrgst_bulk` 은 그대로 남는다(#428 검사 🟡4)."""
        _write(str(tmp_path / "bldrgst_bulk" / "202610" / "title.zip"), b"zip")
        _write(str(tmp_path / "Bldrgst_Bulk_Converted_x" / "11680" / "title.jsonl"), b"conv")
        # 반대 방향(s561 검사 🟡1): 접두어가 아닌 원본 이름은 남는다 — 빼는 꼴이 넓어지면 빨간불
        _write(str(tmp_path / "bldrgst_bulk_raw" / "a.zip"), b"raw")
        _write(str(tmp_path / "my_bldrgst_bulk_converted" / "b.zip"), b"mine")
        entries = scan_source(str(tmp_path))
        assert entries == [
            ("bldrgst_bulk/202610/title.zip", 3),
            ("bldrgst_bulk_raw/a.zip", 3),
            ("my_bldrgst_bulk_converted/b.zip", 4),
        ]


# ── 4. 크기 표기 ────────────────────────────────────────────────────────────


class TestHumanSize:
    def test_bytes(self):
        assert human_size(0) == "0B"
        assert human_size(512) == "512B"

    def test_kilobytes(self):
        assert human_size(1024) == "1.0KB"

    def test_megabytes(self):
        assert human_size(1024 * 1024 * 3) == "3.0MB"

    def test_gigabytes(self):
        assert human_size(1024 ** 3 * 15) == "15.0GB"


# ── 5. 해시 ────────────────────────────────────────────────────────────────


class TestSha256:
    def test_known_value_of_empty_file(self, tmp_path):
        p = tmp_path / "empty"
        _write(str(p), b"")
        assert sha256_of(str(p)) == (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )

    def test_content_change_changes_hash(self, tmp_path):
        p = tmp_path / "f"
        _write(str(p), b"aaa")
        first = sha256_of(str(p))
        _write(str(p), b"aab")
        assert sha256_of(str(p)) != first

    def test_large_file_read_in_chunks(self, tmp_path):
        """청크 경계에서 내용이 누락되지 않는지 (chunk_size보다 큰 파일)."""
        p = tmp_path / "big"
        _write(str(p), b"z" * (1024 * 1024 + 7))
        assert sha256_of(str(p), chunk_size=1024) == sha256_of(str(p), chunk_size=64 * 1024)


# ── 6. 1차 대조 (개수·크기) ─────────────────────────────────────────────────


class TestCompareCounts:
    def test_all_present(self, tmp_path):
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "a.txt"), b"abc")
        _write(str(dst / "a.txt"), b"abc")
        missing, mismatch = compare_counts(scan_source(str(src)), str(dst))
        assert missing == [] and mismatch == []

    def test_detects_missing_file(self, tmp_path):
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "a.txt"), b"abc")
        os.makedirs(str(dst), exist_ok=True)
        missing, mismatch = compare_counts(scan_source(str(src)), str(dst))
        assert missing == ["a.txt"] and mismatch == []

    def test_detects_size_mismatch(self, tmp_path):
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "a.txt"), b"abcdef")
        _write(str(dst / "a.txt"), b"abc")
        missing, mismatch = compare_counts(scan_source(str(src)), str(dst))
        assert missing == [] and mismatch == ["a.txt"]

    def test_nested_path_is_resolved(self, tmp_path):
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "sub" / "a.txt"), b"ab")
        _write(str(dst / "sub" / "a.txt"), b"ab")
        missing, mismatch = compare_counts(scan_source(str(src)), str(dst))
        assert missing == [] and mismatch == []

    def test_same_size_different_content_is_not_caught(self, tmp_path):
        """크기 대조로는 내용 손상을 못 잡는다 — 그래서 --verify(해시)가 따로 있다."""
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "a.txt"), b"aaa")
        _write(str(dst / "a.txt"), b"bbb")
        missing, mismatch = compare_counts(scan_source(str(src)), str(dst))
        assert missing == [] and mismatch == []


# ── 7. 매니페스트 왕복 + 손상 탐지 ──────────────────────────────────────────


class TestManifestRoundTrip:
    def _prepare(self, tmp_path):
        src, dst = tmp_path / "s", tmp_path / "d"
        _write(str(src / "a.txt"), b"hello")
        _write(str(src / "sub" / "b.txt"), b"world!")
        entries = scan_source(str(src))
        manifest = build_manifest(str(src), entries)
        os.makedirs(str(dst), exist_ok=True)
        for rel, _size in entries:
            _write(str(dst / rel), open(str(src / rel), "rb").read())
        with open(os.path.join(str(dst), MANIFEST_NAME), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False)
        return str(src), str(dst)

    def test_manifest_shape(self, tmp_path):
        src = tmp_path / "s"
        _write(str(src / "a.txt"), b"hello")
        m = build_manifest(str(src), scan_source(str(src)))
        assert m["file_count"] == 1
        assert m["total_bytes"] == 5
        assert m["files"]["a.txt"]["size"] == 5
        assert len(m["files"]["a.txt"]["sha256"]) == 64
        assert "generated_at_kst" in m

    def test_verify_passes_on_intact_backup(self, tmp_path):
        _src, dst = self._prepare(tmp_path)
        _manifest, missing, corrupt = verify_backup(dst)
        assert missing == [] and corrupt == []

    def test_verify_detects_silent_corruption(self, tmp_path):
        """크기는 그대로인 채 내용만 바뀐 손상 — 1차 대조는 못 잡는 종류."""
        _src, dst = self._prepare(tmp_path)
        _write(os.path.join(dst, "a.txt"), b"HELLO")  # 5바이트 그대로
        _manifest, missing, corrupt = verify_backup(dst)
        assert missing == [] and corrupt == ["a.txt"]

    def test_verify_detects_deleted_file(self, tmp_path):
        _src, dst = self._prepare(tmp_path)
        os.remove(os.path.join(dst, "sub", "b.txt"))
        _manifest, missing, corrupt = verify_backup(dst)
        assert missing == ["sub/b.txt"] and corrupt == []

    def test_verify_without_manifest_raises(self, tmp_path):
        dst = tmp_path / "d"
        os.makedirs(str(dst), exist_ok=True)
        with pytest.raises(RuntimeError) as e:
            verify_backup(str(dst))
        assert "해시 목록이 없습니다" in str(e.value)


# ── 8. 대상 드라이브 확인 ───────────────────────────────────────────────────


class TestCheckDestination:
    def test_existing_path_passes(self, tmp_path):
        check_destination(str(tmp_path / "not-created-yet"))  # 예외가 없으면 통과

    def test_missing_drive_raises(self, monkeypatch):
        """외장 드라이브를 안 꽂은 채 실행하면 조용히 성공해선 안 된다.

        check_destination은 os.path.splitdrive로 드라이브 문자를 뽑아 그 드라이브가
        마운트돼 있는지 본다. POSIX(CI=Ubuntu)에는 드라이브 개념이 없어 splitdrive가
        항상 빈 문자열을 돌려주고, 그러면 검사 자체가 조용히 no-op된다 — 그래서
        예전엔 os.name=='nt'가 아니면 통째로 스킵했다(CI에서 이 안전장치가 한 번도
        안 돎).

        여기서는 os.path를 표준 라이브러리 ntpath(윈도우 경로 규칙)로 통째로 바꿔치기해,
        실행 OS와 무관하게 '윈도우처럼 경로를 해석했을 때 그 드라이브가 없으면 막는다'는
        실제 로직을 그대로 실행시킨다. Q: 드라이브는 이 프로젝트가 실제로 쓰는 외장 SSD
        문자(F:)와 다른, 존재할 리 없는 문자다.

        ⛔ splitdrive 하나만 바꾸면 안 된다 — 2026-08-13에 그렇게 했다가 Windows에서만
           통과하고 CI(Ubuntu)에서 터졌다. check_destination은 splitdrive **전에**
           os.path.abspath를 부르는데, POSIX 규칙의 abspath는 'Q:\\...'를 상대경로로 보고
           앞에 현재 폴더를 붙인다:
               ntpath.abspath('Q:\\x')   -> 'Q:\\x'                (드라이브 Q:)
               posixpath.abspath('Q:\\x') -> '/현재폴더/Q:\\x'      (드라이브 없음 → 통과)
           경로 규칙은 **한 벌로** 바꿔야 흉내가 성립한다.
        """
        monkeypatch.setattr(backup_raw.os, "path", ntpath)
        with pytest.raises(RuntimeError) as e:
            check_destination(r"Q:\sangga-raw-backup")
        assert "연결" in str(e.value)

    def test_missing_drive_raises_with_posix_separator(self, monkeypatch):
        """구분자가 '/'인 환경(=CI Ubuntu)에서도 막아야 한다.

        위 테스트만으로는 **윈도우에서 개발하면 이 결함을 못 본다.** 실행 OS가 윈도우면
        os.sep이 어차피 '\\'라 흉내가 저절로 맞아떨어지기 때문이다. 2026-08-13에 정확히
        그렇게 로컬 984개가 전부 초록인 채 CI만 빨간불이 났다.

        그래서 여기서는 os.sep까지 POSIX 쪽('/')으로 바꿔 CI 조건을 윈도우에서도
        재현한다 — 이 테스트가 그 사각지대를 메우는 유일한 장치다.
        """
        monkeypatch.setattr(backup_raw.os, "path", ntpath)
        monkeypatch.setattr(backup_raw.os, "sep", "/")
        with pytest.raises(RuntimeError) as e:
            check_destination(r"Q:\sangga-raw-backup")
        assert "연결" in str(e.value)

    def test_existing_drive_passes_under_windows_rules(self, monkeypatch):
        """반대로 있는 드라이브를 막으면 안 된다 (과잉 차단 방지)."""
        monkeypatch.setattr(backup_raw.os, "path", ntpath)
        monkeypatch.setattr(ntpath, "isdir", lambda p: True)
        check_destination(r"Q:\sangga-raw-backup")  # 예외가 없으면 통과


class TestFreeSpace:
    def test_returns_positive_for_existing_dir(self, tmp_path):
        free = free_space_bytes(str(tmp_path))
        assert free is not None and free > 0

    def test_walks_up_to_existing_parent(self, tmp_path):
        """대상 폴더는 아직 없을 수 있다 — 상위로 거슬러 올라가 재야 한다."""
        free = free_space_bytes(str(tmp_path / "a" / "b" / "c"))
        assert free is not None and free > 0


class TestFreeSpaceNeedsOnlyNewBytes:
    """여유 공간 검사는 원본 전체가 아니라 「이번에 새로 복사할 양」과 비교한다.

    robocopy /E 는 이미 백업에 있는 파일을 다시 쓰지 않는다. 원본 전체와 비교하면
    새로 복사할 양이 작아도 원본이 커지는 날 백업을 거부한다(백로그 ⓙ).
    가짜로 바꾸는 것은 free_space_bytes 하나뿐 — compare_counts·scan_source 는 진짜다.
    """

    def _run(self, monkeypatch, tmp_path, src_files, dst_files, free):
        src = tmp_path / "src"
        dst = tmp_path / "dst"
        for name, n in src_files.items():
            _write(str(src / name), b"x" * n)
        for name, n in dst_files.items():
            _write(str(dst / name), b"y" * n)
        monkeypatch.setattr(backup_raw, "free_space_bytes", lambda _p: free)
        monkeypatch.setattr(
            sys, "argv", ["backup_raw.py", "--source", str(src), "--dest", str(dst), "--dry-run"]
        )
        return backup_raw.main()

    def test_need_greater_than_free_fails(self, monkeypatch, tmp_path, capsys):
        # 원본 3파일(10·20·30) 중 10·20 이 대상에 같은 크기로 있음 → 필요 30 > 여유 25
        code = self._run(
            monkeypatch, tmp_path, {"a": 10, "b": 20, "c": 30}, {"a": 10, "b": 20}, free=25
        )
        out = capsys.readouterr().out
        assert code == 1
        assert "여유 공간이 이번에 새로 복사할 양보다 작습니다" in out
        assert "이번에 새로 복사할 양 : 30B (파일 1개)" in out

    def test_total_greater_than_free_but_need_fits_passes(self, monkeypatch, tmp_path, capsys):
        # 원본 전체 60 > 여유 25 이지만 전부 이미 백업돼 있어 필요 0 → 통과
        code = self._run(
            monkeypatch,
            tmp_path,
            {"a": 10, "b": 20, "c": 30},
            {"a": 10, "b": 20, "c": 30},
            free=25,
        )
        out = capsys.readouterr().out
        assert code == 0
        assert "이번에 새로 복사할 양 : 0B (파일 0개)" in out

    def test_empty_destination_needs_whole_source(self, monkeypatch, tmp_path, capsys):
        # 대상 폴더가 아직 없거나 비어 있으면 전부 빠진 것 → 필요 = 원본 전체 60 > 여유 25
        code = self._run(monkeypatch, tmp_path, {"a": 10, "b": 20, "c": 30}, {}, free=25)
        out = capsys.readouterr().out
        assert code == 1
        assert "이번에 새로 복사할 양 : 60B (파일 3개)" in out

    def test_size_mismatch_file_counts_as_need(self, monkeypatch, tmp_path, capsys):
        # a 는 대상에 있지만 크기가 달라 다시 복사된다 → 필요 10 > 여유 5
        code = self._run(
            monkeypatch, tmp_path, {"a": 10, "b": 20}, {"a": 3, "b": 20}, free=5
        )
        out = capsys.readouterr().out
        assert code == 1
        assert "이번에 새로 복사할 양 : 10B (파일 1개)" in out

    def test_free_equal_to_need_passes(self, monkeypatch, tmp_path, capsys):
        # 경계 — 여유 30 = 필요 30 이면 들어간다(통과) · 여유 29 면 거부
        src = {"a": 10, "b": 20, "c": 30}
        dst = {"a": 10, "b": 20}
        assert self._run(monkeypatch, tmp_path, src, dst, free=30) == 0
        capsys.readouterr()
        assert self._run(monkeypatch, tmp_path, src, dst, free=29) == 1
