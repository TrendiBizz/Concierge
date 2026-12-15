"""Install one private daily job under the logged-in Mac user's account."""
from pathlib import Path
import os,subprocess,plistlib
home=Path.home()
base=home/'OpenBot/Shared/trendi-seo'
out=base/'review'
out.mkdir(mode=0o700,exist_ok=True)
subprocess.run([str(home/'.cargo/bin/rustc'),'-O',str(Path(__file__).resolve().with_name('compare.rs')),'-o',str(out/'compare')],check=True)
name='com.trendi.search-evidence'
target=home/'Library/LaunchAgents'/(name+'.plist')
job=dict(Label=name,ProgramArguments=[str(base/'.venv/bin/python'),str(Path(__file__).resolve().with_name('cycle.py'))],
         StartCalendarInterval=dict(Hour=8,Minute=20),ProcessType='Background',LowPriorityIO=True,
         StandardOutPath=str(out/'job.log'),StandardErrorPath=str(out/'job-error.log'))
data=plistlib.dumps(job)
if target.exists() and target.read_bytes()!=data:raise SystemExit('A different job already uses this name')
target.write_bytes(data)
domain='gui/'+str(os.getuid())
if subprocess.run(['launchctl','print',domain+'/'+name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
    subprocess.run(['launchctl','bootstrap',domain,str(target)],check=True)
print(domain+'/'+name)
