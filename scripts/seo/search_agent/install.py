"""Build the Rust comparison binary for the existing Hermes review job."""
from pathlib import Path
import subprocess

if __name__ == '__main__':
    out = Path.home()/'OpenBot/Shared/trendi-seo/review'
    out.mkdir(mode=0o700,exist_ok=True,parents=True)
    subprocess.run([str(Path.home()/'.cargo/bin/rustc'),'-O',str(Path(__file__).resolve().with_name('compare.rs')),'-o',str(out/'compare')],check=True)
