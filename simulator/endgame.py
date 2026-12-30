"""Learn a continuation table for the no-emblem fight from this model alone."""
from engine import *
from stages import K

def build(home=HERE,deck=K,fine=None):
    cmd=r"""$ErrorActionPreference='Stop'
    $src='../ok_tasks/wwduel/numeric'
    $files=@('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs') | ForEach-Object { Join-Path $src $_ }
    Add-Type -Path ($files+@('Endgame.cs')) -CompilerOptions '/optimize+'
    [DuelLab.Lab]::Fit($env:DUEL_TARGET,($env:DUEL_FINE -eq '1'))"""
    env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
    env['DUEL_TARGET']=str(fine.resolve() if fine else (home/'../ok_tasks/wwduel/numeric/race.bin.gz').resolve())
    env['DUEL_FINE']='1' if fine else '0'
    lines=[dict(**packet(),threads=1),job(60,7,deck,1,1,0)]
    subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',cmd],cwd=home,
                   input=''.join(json.dumps(x)+'\n' for x in lines).encode(),env=env,check=True)
def shop(directory,early=False):
    from offline import ALL
    from shop_check import targeted
    if early:
        kits=[(35,(3,(3,9,10,10,33,x),(21,28)),7) for x in (38,33)]
        kits+=[(47,(4,(9,10,10,33,33,39),(21,28)),9),(41,(4,(4,9,11,13,39,39),(21,26,28)),8)]
    else:
        kits=[(i,*targeted(i,(None,8,None))[:2]) for i in (35,28,47)]
    env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
    directory.mkdir(parents=True,exist_ok=True)
    tables=dict(**packet(),threads=1)
    if early:build(fine=directory/'early-40117.bin.gz')
    for i,b,a in kits:
        lines=[tables,job(i,ALL[i]['rank'],b,a,1,0)]
        subprocess.run(['pwsh','-NoProfile','-NonInteractive','-File',str(HERE/'shop.ps1'),
                        '-Train',str(directory.resolve())],cwd=HERE,
                       input=''.join(json.dumps(x)+'\n' for x in lines).encode(),env=env,check=True)
if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument('--shop',type=Path,help='output directory for offline shop tables')
    cli.add_argument('--early',type=Path,help='output directory for optional early-route policies')
    args=cli.parse_args()
    if args.early:shop(args.early,True)
    elif args.shop:shop(args.shop)
    else:build()
