using System;
using System.IO;
using System.IO.Compression;
using System.Text.Json;

namespace DuelLab {
public static partial class Lab {
    public static void FitShop(string dir){
        var opts=new JsonSerializerOptions{IncludeFields=true};
        Init(JsonSerializer.Deserialize<Tables>(Console.ReadLine(),opts));
        var j=JsonSerializer.Deserialize<Job>(Console.ReadLine(),opts);
        string output=Path.Combine(dir,$"shop-{j.weather}.bin.gz");
        if(j.weather==40406)new ElixirPlan(dir,ElixirPlan.Kind(j.dice)).Train(j);
        else if(j.weather==40207)GrayPlan.Train(j,output);
        else if(j.weather==40408&&Array.IndexOf(j.dice,38)<0)
            new ShopPlan(j.weather,dir,true).Fit(j,Path.Combine(dir,"early-40408.bin.gz"));
        else new ShopPlan(j.weather,dir).Fit(j,output);
    }
    sealed partial class ShopPlan {
        // Approximate the opponent turn separately from the evaluation streams.
        // For 40102 the player loses 650 and the opponent loses 520 per action.
        float[,] Damage(Job j,int h,ref RandomStream rng){
            var hist=new float[RH,21];
            var me=new Gear(4,3,j.dice,j.items,1,-1);
            const int n=18000;
            var res=new Result();
            for(int a=0;a<3;a++){
                var opp=Opponent(j,a,0);
                for(int f=0;f<n;f++){
                    var p=new Fighter(me,6500){hp=(h-1)*650};
                    var q=new Fighter(opp,5200){hp=3200};
                    Act(ref q,ref p,40102,0,1,false,ref rng,res,a);
                    if(p.hp<=0)continue;
                    int z=Math.Clamp((q.hp-2680+50)/100,0,20);
                    int low=p.hp/650;
                    float w=(p.hp%650)/650f;
                    hist[low,z]+=1-w;
                    if(w>0)hist[low+1,z]+=w;
                }
            }
            for(int y=0;y<h;y++)for(int z=0;z<=20;z++)hist[y,z]/=n*3;
            return hist;
        }
        float Interpolate(float[] all,int early,int h,int target) {
            if(target<=0)return 1;
            if(h<=1)return 0;
            int top=(target+199)/200;
            int a=early*(RH*RT*RM*RB)+Base(h,top,Pack(63,0));
            float w=(top*200-target)/200f;
            float low=top==1?all[a]:all[a-RM*RB];
            return all[a]+w*(low-all[a]);
        }

        // Joyce's heat is hidden. Sample it separately for opening and later turns.
        // The late-round estimate truncates the recursion; the duel still plays out.
        float[] Reply(Job j,float[] all,int round,int phase,int blood,ref RandomStream rng){
            var me=new Gear(4,2,j.dice,j.items,1,-1);
            const int n=500;
            var res=new Result();
            float[] e=new float[RT];
            if(blood<=0)return e;
            for(int a=0;a<3;a++){
                var opp=Opponent(j,a,0);
                for(int i=1;i<RT;i++)for(int f=0;f<n;f++){
                    var p=new Fighter(me,5000){hp=blood};
                    var q=new Fighter(opp,2100){hp=150*i,heat2=(round==1?3:4)+rng.Draw(round==1?6:10)};
                    Act(ref q,ref p,40408,phase,round,false,ref rng,res,a);
                    if(p.hp<=0)continue;
                    int next=phase;
                    if(q.hp<=0){
                        if(phase==1){e[i]++;continue;}
                        next=1;q.hp=2100;
                    }
                    int y=Math.Clamp((p.hp+225)/450,1,12);
                    int z=Math.Clamp((q.hp+75)/150,1,14);
                    int index=StageBlock(round+1,next)+Base(y,z,Pack(63,0));
                    e[i]+=round>=6?(float)(.1*y*(next+.1)*(1-z*.045)):all[index];
                }
            }
            for(int i=1;i<RT;i++)e[i]/=3*n;
            e[0]=e[1];
            return e;
        }

        // Backward induction over the points already held. Every legal move adds
        // points, and a bust leaves the opponent the same turn as banking zero.
        void Solve(float[] val,int goal,Rolls[] patterns,float win){
            for(int b=goal;b<RB;b++)val[b]=win;
            for(int b=goal-1;b>=0;b--){
                for(int k=1;k<RM;k++){
                    var tab=patterns[k];if(tab==null)continue;
                    double sum=0;
                    int seen=0;
                    for(int r=0;r<tab.counts.Length;r++){
                        int n=tab.counts[r];
                        float best=0;
                        for(int p=tab.begin[r];p<tab.begin[r+1];p++){
                            int action=tab.endpoints[p];
                            int next=b+action%RB;
                            if(next>=goal){best=win;break;}
                            best=Math.Max(best,Math.Max(val[next],val[b+action]));
                        }
                        seen+=n;sum+=n*best;
                    }
                    val[k*RB+b]=(float)((sum+(tab.draws-seen)*val[0])/tab.draws);
                }
            }
        }
        internal void Fit(Job j,string file){
            var rng=new RandomStream(7795302632939UL);
            var kit=new Gear(4,drain?3:2,dice,items,1,-1);
            var patterns=new Rolls[RM];
            for(int hot=0;hot<=1;hot++)for(int mask=1;mask<=63;mask++){
                int slot=Pack(mask,hot);
                if(patterns[slot]==null)patterns[slot]=Transitions(kit,mask,hot,ref rng,rule,RM,RB,Pack);
            }
            var all=new float[blocks*RB*RM*RT*RH];
            int full=Pack(63,0);
            if(drain){
                for(int early=0;early<=1;early++)
                for(int h=2;h<=(early==0?8:10);h++){
                    int nx=h==10?1:0;
                    float[,] histogram=Damage(j,h,ref rng);
                    int health=h,mode=early;
                    System.Threading.Tasks.Parallel.For(h==10?26:1,27,new System.Threading.Tasks.ParallelOptions{MaxDegreeOfParallelism=6},q=>{
                        float[] val=new float[RB*RM];
                        int goal=(Target(200*q,mode)+24)/25;
                        for(int b=0;b<goal;b++){
                            int bank=25*b;
                            int paid=(bank+ShopPoints(kit,bank));
                            if(mode>0)paid=(paid*110+50)/100;
                            int left=q*200-paid;
                            if(left<=0){val[b]=1;continue;}
                            for(int y=0;y<health;y++)
                            for(int z=0;z<=20;z++)if(histogram[y,z]>0){
                                int remain=Math.Min(5200,left+100*z)-520;
                                val[b]+=histogram[y,z]*Interpolate(all,nx,y,remain);
                            }
                        }
                        Solve(val,goal,patterns,1);
                        Array.Copy(val,0,all,mode*(RT*RH*RM*RB)+Base(health,q),val.Length);
                    });
                    Console.WriteLine($"early {early} hp {h} model {all[early*(RT*RH*RM*RB)+Base(h,26,full)]:P2}");
                }
            }else{
                for(int r=6;r>0;r--){
                    int round=r;
                    System.Threading.Tasks.Parallel.For(1,13,new System.Threading.Tasks.ParallelOptions{MaxDegreeOfParallelism=8},h=>{
                        if(round==1&&h!=12)return;
                        var gen=new RandomStream((ulong)(1924581427+round*123892+h*278857)*0x51f5d4893UL);
                        var advance=Reply(j,all,round,1,450*h,ref gen);
                        var last=Reply(j,all,round,1,450*h-100,ref gen);
                        var first=Reply(j,all,round,0,450*h,ref gen);
                        for(int phase=0;phase<=1;phase++){
                            if(round==1&&phase==1)continue;
                            var curve=phase==0?first:last;
                            for(int q=round==1?14:1;q<=14;q++){
                                float[] val=new float[RB*RM];
                                int goal=(Target(150*q,round%2)+24)/25;
                                float win=phase==1?1:advance[14];
                                for(int b=0;b<goal;b++){
                                    int left=q*150-(25*b*(round%2==1?85:100)+50)/100;
                                    if(left<=0){val[b]=win;continue;}
                                    int lo=left/150,hi=Math.Min(14,lo+1);
                                    val[b]=curve[lo]+(curve[hi]-curve[lo])*(left%150)/150f;
                                }
                                Solve(val,goal,patterns,win);
                                Array.Copy(val,0,all,StageBlock(round,phase)+Base(h,q),val.Length);
                            }
                        }
                    });
                    Console.WriteLine($"r {r} model {all[StageBlock(round,0)+Base(12,14,full)]:P2}");
                }
            }
            using var output=new GZipStream(File.Create(file),CompressionLevel.Optimal);
            using var writer=new BinaryWriter(output);
            writer.Write(tag);
            foreach(var f in all)writer.Write((ushort)Math.Clamp((int)Math.Round(f*65535),0,65535));
        }
    }
}
}
