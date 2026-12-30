"""Learn a continuation table for the no-emblem fight from this model alone."""
from engine import *
from stages import K

def build(home=HERE,deck=K):
    cmd=r"""$ErrorActionPreference='Stop'
    $src='../ok_tasks/wwduel/numeric'
    $files=@('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs') | ForEach-Object { Join-Path $src $_ }
    Add-Type -Path ($files+@('Endgame.cs')) -CompilerOptions '/optimize+'
    [DuelLab.Lab]::Fit((Join-Path $src 'race.bin.gz'))"""
    env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
    lines=[dict(**packet(),threads=1),job(60,7,deck,1,1,0)]
    subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',cmd],cwd=home,
                   input=''.join(json.dumps(x)+'\n' for x in lines).encode(),env=env,check=True)
def shop(directory):
    from offline import ALL
    from shop_check import targeted
    env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
    directory.mkdir(parents=True,exist_ok=True)
    tables=dict(**packet(),threads=1)
    for i in (35,28,47):
        b,a,_=targeted(i,(None,8,None))
        lines=[tables,job(i,ALL[i]['rank'],b,a,1,0)]
        subprocess.run(['pwsh','-NoProfile','-NonInteractive','-File',str(HERE/'shop.ps1'),
                        '-Train',str(directory.resolve())],cwd=HERE,
                       input=''.join(json.dumps(x)+'\n' for x in lines).encode(),env=env,check=True)
if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument('--shop',type=Path,help='output directory for offline shop tables')
    args=cli.parse_args()
    if args.shop:shop(args.shop)
    else:build()
