using System;
using System.IO;
using System.IO.Compression;
using System.Text.Json;
using System.Collections.Generic;

namespace DuelLab {
public static partial class Lab {
    sealed class Rolls{
        public int[] begin,counts,endpoints;
        public int draws;
    }
    // Aggregate all functionally identical rolls. An action is represented by
    // its score and successor multiset. At a fixed successor higher scores dominate.
    static Rolls Transitions(Gear g,int active,int hot, ref RandomStream rng,
                             int rule=40117,int states=RM,int banks=RB,Func<int,int,int> pack=null){
        pack??=Pack;
        var frequencies=new Dictionary<string,int>();
        var q=new Fighter(g,5200);
        var p=new Fighter(g,6500);
        var t=new Turn{hot=hot};
        var moves=new Move[64];
        int draws=Count(active) switch {1=>3000,2=>6500,3=>12000,4=>21000,5=>33000,_=>72000};
        var f=new int[6];
        int[] choices=new int[states];
        char[] tmp=new char[states];
        for(int j=0;j<draws;j++){
            int yellow=0;
            Array.Clear(f);Array.Clear(moves);Array.Clear(choices);
            Draw(g,f,active,ref t,ref p,rule,ref rng,ref yellow);
            Choose(p,q,f,active,t,rule,0,1,Profile(g,0),true,0,null,moves);
            for(int m=active;m!=0;m=(m-1)&active){
                if(moves[m].mask==0)continue;
                int dest=m==active?pack(63,1):pack(active^m,hot);
                // Both shop decks equip rainbow candy. Round each roll to a 25 point bin.
                int value=Math.Min(banks-1,g.Has(21)?(moves[m].value+30+12)/25:moves[m].value/50);
                choices[dest]=Math.Max(value,choices[dest]);
            }
            int len=0;
            for(int k=1;k<states;k++)if(choices[k]>0)tmp[len++]=(char)(k*banks+choices[k]);
            if(len>0){
                var key=new string(tmp,0,len);
                frequencies.TryGetValue(key,out int n);
                frequencies[key]=n+1;
            }
        }
        var keys=new List<int>();
        var marks=new List<int>{0};
        var count=new List<int>();
        foreach(var entry in frequencies){
            foreach(char a in entry.Key)keys.Add(a);
            marks.Add(keys.Count);count.Add(entry.Value);
        }
        return new Rolls{begin=marks.ToArray(),counts=count.ToArray(),endpoints=keys.ToArray(),draws=draws};
    }
    static float[] OpponentDamage(Job j,int h,ref RandomStream rng,int health){
        var hist=new float[6500/health+1];
        var me=new Gear(1,1,j.dice,Array.Empty<int>(),1,-1);
        const int n=30000;
        var res=new Result();
        for(int a=0;a<3;a++){
            var opponent=Opponent(j,a,0);
            for(int z=0;z<n;z++){
                var p=new Fighter(me,health*h);
                var q=new Fighter(opponent,5200);
                Act(ref q,ref p,0,0,1,false,ref rng,res,a);
                int damage=health*h-p.hp;
                if(p.hp<=0)continue;
                if(damage==0){hist[0]+=1;continue;}
                int b=Math.Min(h,Math.Max(1,(damage+health/2)/health));
                hist[b]+=1;
            }
        }
        for(int k=0;k<hist.Length;k++)hist[k]/=3*n;
        return hist;
    }
    // Work upwards in player survival and opponent health. Empty turns can
    // self-loop, so iterate their probability contribution until stable.
    public static void Fit(string file,bool fine=false){
        int health=fine?250:500,bins=fine?2:4;
        int targets=104/bins+1,rows=6500/health+1;
        int Index(int h,int target,int state=0)=>((h*targets+target)*RM+state)*RB;
        var opts=new JsonSerializerOptions{IncludeFields=true};
        Init(JsonSerializer.Deserialize<Tables>(Console.ReadLine(),opts));
        var job=JsonSerializer.Deserialize<Job>(Console.ReadLine(),opts);
        var rng=new RandomStream(9559302632939UL);
        var kit=new Gear(1,1,new[]{9,10,10,33,33,38},Array.Empty<int>(),1,-1);
        var patterns=new Rolls[RM];
        for(int hot=0;hot<=1;hot++)
        for(int mask=1;mask<=63;mask++){
            int slot=Pack(mask,hot);
            if(patterns[slot]==null)patterns[slot]=Transitions(kit,mask,hot,ref rng);
        }
        float[] val=new float[RB*RM];
        float[] all=new float[RB*RM*targets*rows];
        int full=Pack(63,0);
        for(int h=1;h<rows;h++){
            var damage=OpponentDamage(job,h,ref rng,health);
            for(int target=1;target<targets;target++){
                int off=Index(h,target);
                int goal=target*bins;
                for(int b=0;b<goal;b++){
                    int rem=goal-b;
                    int upper=(rem+bins-1)/bins;
                    int lower=Math.Max(1,rem/bins);
                    double w=(rem%bins)/(double)bins,win=0;
                    for(int d=0;d<h;d++){
                        float x=all[Index(h-d,lower,full)];
                        float y=all[Index(h-d,upper,full)];
                        win+=damage[d]*(x+(y-x)*w);
                    }
                    val[b]=(float)win;
                }
                for(int k=0;k<RM;k++)
                    for(int b=goal;b<RB;b++)val[k*RB+b]=1;
                float initial=val[0];
                for(int pass=0;pass<4;pass++){
                    // With positive points all successors have a strictly larger bank.
                    for(int b=goal-1;b>=0;b--){
                        for(int k=1;k<RM;k++){
                            var tab=patterns[k];
                            if(tab==null)continue; // an empty multiset immediately refills
                            double sum=0;
                            int seen=0;
                            for(int row=0;row<tab.counts.Length;row++){
                                int n=tab.counts[row];
                                float best=0;
                                for(int pos=tab.begin[row];pos<tab.begin[row+1];pos++){
                                    int action=tab.endpoints[pos];
                                    int next=b+action%RB;
                                    if(next>=goal){best=1;break;}
                                    best=Math.Max(best,Math.Max(val[next],val[b+action]));
                                }
                                seen+=n;
                                sum+=n*best;
                            }
                            val[k*RB+b]=(float)((sum+(tab.draws-seen)*val[0])/tab.draws);
                        }
                    }
                    float adjusted=initial+damage[0]*val[full*RB];
                    if(Math.Abs(val[0]-adjusted)<.00005)break;
                    val[0]=adjusted;
                }
                Array.Copy(val,0,all,off,RM*RB);
            }
            Console.WriteLine($"HP {h*health}  model {all[Index(h,targets-1,full)]:P2}");
        }
        using var output=new GZipStream(File.Create(file),CompressionLevel.Optimal);
        using var writer=new BinaryWriter(output);
        writer.Write(0x50117);
        foreach(var f in all)writer.Write((ushort)Math.Clamp((int)Math.Round(f*65535),0,65535));
    }
}
}
