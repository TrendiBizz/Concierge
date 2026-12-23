"""Host scripts must not decide anything on `podman ... | grep -q`: under pipefail it fails at random."""
import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
FILES = sorted([*SCRIPTS.glob("asterisk/*.sh"), SCRIPTS / "vps" / "redeploy-api.sh"])


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_podman_output_is_read_in_full_and_log_options_come_first(path):
    code = [line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")]
    early_exit = [line for line in code if re.search(r"\bpodman\b[^|]*\|\s*grep\s+-\w*[qm]", line)]
    late_option = [line for line in code if re.search(r"podman logs [^-\s]\S* .*--(since|tail)", line)]
    assert not early_exit and not late_option
