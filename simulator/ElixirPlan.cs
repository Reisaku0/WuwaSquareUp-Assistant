using System;
using System.IO;
using System.IO.Compression;
using System.Collections.Generic;
using System.Threading.Tasks;

namespace DuelLab {
public static partial class Lab {
    // Brandon. Axis order is stage, health, elixir pip, initial enemy HP,
    // number of elixirs spent, active dice and total points won this turn.
    // Already-paid direct damage survives a bust. A banked surplus never
    // carries into the next stage. HP and points are binned only for planning.
    sealed class ElixirPlan {
        const int H=8,Q=20,V=4,B=77;
        readonly int M,S;
        readonly int[] Dice;
        internal readonly string Filename;
        readonly Lazy<ushort[]> play;
        internal static int Kind(int[] dice)=>Array.IndexOf(dice,3)<0?0:Array.IndexOf(dice,38)>=0?1:2;
        internal ElixirPlan(string dir,int kind){
            Dice=kind switch {
                0=>new[]{9,10,10,38,38,33},
                1=>new[]{9,10,10,33,38,3},
                2=>new[]{9,10,10,33,33,3},
                _=>throw new InvalidDataException("unknown elixir deck")
            };
            M=kind==1?97:73;
            S=V*M*B;
            Filename=Path.Combine(dir,kind==0?"shop-40406.bin.gz":$"early-40406-{kind}.bin.gz");
            play=new Lazy<ushort[]>(Load);
        }
        int Pack(int m,int hot)=>M==73?Lab.Pack(m,hot):1+(m&1)+2*Count(m&6)+6*(m>>3)+(hot==0?0:48);
        int Addr(int stage,int h,int ep,int q)=>(((stage*H+h)*4+ep)*Q+q)*S;
        static int Index(int n)=>n==6?3:n-2;
        static int Health(int h)=>h*650+100;
        static int Band(int hp)=>Math.Clamp((hp+225)/650,1,7);
        ushort[] Load(){
            using var src=new GZipStream(File.OpenRead(Filename),CompressionMode.Decompress);
            using var data=new BinaryReader(src);
            if(data.ReadInt32()!=0x60406)throw new InvalidDataException("unexpected elixir table");
            var values=new ushort[2*H*4*Q*S];
            for(int i=0;i<values.Length;i++)values[i]=data.ReadUInt16();
            return values;
        }
        internal double Decide(Gear g,int bits,in Turn t,int points,int hp,int enemy,int stage,int used,int direct,int cost,int kept,out bool roll){
            if(g.map==null){
                if(g.core!=3||g.n!=6||g.level!=2||g.items!=((1UL<<21)|(1UL<<28)))throw new InvalidDataException();
                MapDeck(g,Dice);
                if(g.map==null)throw new InvalidDataException();
            }
            int q=Math.Clamp((enemy+100*(t.vials+used)-direct+50)/100,1,19);
            int bank=Math.Clamp((points+q*100-enemy+direct+12)/25,0,4*q-1);
            int pos=Addr(stage,Band(hp),Index(t.elixir),q)+bank;
            int m=Pack(bits==0?63:g.map[bits],bits==0?1:t.hot);
            var z=play.Value;
            int a=z[pos],c=z[pos+((t.vials+used)*M+m)*B];
            roll=c>a;
            // The 100 HP cost of a group is worth about 800 units on this
            // 65535-point probability scale in the training sample.
            return Math.Max(a,c)-(cost>0?800:0)-kept*.001;
        }
        sealed class Moves{
            internal int[] index,count,actions;
            internal int total;
        }
        Moves Edges(Gear g,int stage,int ep,int spent,int mask,int hot){
            var rng=new RandomStream(546812478931UL+(ulong)(1231*mask+571*ep+hot*17));
            var freq=new Dictionary<string,int>();
            var p=new Fighter(g,4250);var q=new Fighter(g,1900);
            var t=new Turn{hot=hot,elixir=ep,vials=spent};
            int n=Count(mask) switch{1=>720,2=>1440,3=>2700,4=>5200,5=>7800,_=>19000};
            int[] f=new int[6];
            Move[] mv=new Move[64];
            char[] acts=new char[128];
            for(int k=0;k<n;k++){
                int yellow=0,sz=0;
                Array.Clear(f);Array.Clear(mv);
                Draw(g,f,mask,ref t,ref p,40406,ref rng,ref yellow);
                Choose(p,q,f,mask,t,40406,stage,1,Profile(g,ep),true,0,null,mv);
                for(int m=mask;m!=0;m=(m-1)&mask){
                    if(mv[m].mask==0)continue;
                    int next=Pack(m==mask?63:mask^m,m==mask?1:hot)+(spent+mv[m].elix)*M;
                    int score=Math.Min(B-1,(mv[m].value+100*mv[m].elix+30+12)/25);
                    // Emerald deals its own direct hit without using a vial.
                    acts[sz++]=(char)(mv[m].direct/100-mv[m].elix);
                    acts[sz++]=(char)(((next*B+score)<<1)+(mv[m].cost>0?1:0));
                }
                if(sz==0)continue;
                var key=new string(acts,0,sz);
                freq.TryGetValue(key,out int f0);freq[key]=f0+1;
            }
            var counts=new List<int>();var actions=new List<int>();var index=new List<int>{0};
            foreach(var kv in freq){
                counts.Add(kv.Value);
                for(int z=0;z<kv.Key.Length;z+=2)actions.Add((kv.Key[z]<<16)|kv.Key[z+1]);
                index.Add(actions.Count);
            }
            return new Moves{total=n,index=index.ToArray(),count=counts.ToArray(),actions=actions.ToArray()};
        }
        // An enemy turn may include self-damage, healing or a stage change.
        // Approximate a nonlethal turn with at least one health bin of progress.
        float[] After(Job j,int phase,int h,float[,,] start){
            var val=new float[B];
            var me=new Gear(3,2,Dice,new[]{21,28},1,-1);
            var rng=new RandomStream(970652147503UL+(ulong)(131*h+91*phase));
            var res=new Result();
            const int n=1100;
            for(int sc=0;sc<3;sc++){
                var enemy=Opponent(j,sc,0);
                for(int i=0;i<B;i++){
                    if(i==0&&phase==1){val[0]=1;continue;}
                    for(int t=0;t<n;t++){
                        int stage=i==0?1:phase;
                        var p=new Fighter(me,4250){hp=Health(h)};
                        var q=new Fighter(enemy,1900){hp=i==0?1900:i*25};
                        Act(ref q,ref p,40406,sc==2?1:stage,1,false,ref rng,res,sc);
                        if(p.hp<=0)continue;
                        if(q.hp<=0){
                            if(stage==1){val[i]+=1;continue;}
                            stage=1;q.hp=1900;
                        }
                        int next=Math.Min(h-1,Band(p.hp));
                        int target=Math.Clamp((q.hp+50)/100,1,19);
                        val[i]+=start[stage,next,target];
                    }
                }
            }
            for(int i=0;i<B;i++)if(i>0||phase==0)val[i]/=3*n;
            return val;
        }
        // With v elixirs consumed, 4*v point bins have already been paid.
        // On a bust only the other bins are lost. Every legal move advances b.
        void Solve(float[] tab,int offset,int goal,Moves[] bank,float[] tail,float penalty){
            for(int b=0;b<goal;b++)tab[offset+b]=tail[goal-b];
            float win=tail[0];
            for(int b=goal-1;b>=0;b--){
                for(int v=0;v<=Math.Min(3,b/4);v++){
                    float bust=tail[goal-v*4];
                    int k0=v*M;
                    for(int k=k0+1;k<k0+M;k++){
                        var z=bank[k];if(z==null)continue;
                        double sum=0;int seen=0;
                        for(int r=0;r<z.count.Length;r++){
                            int n=z.count[r];float best=0;
                            for(int i=z.index[r];i<z.index[r+1];i++){
                                int item=z.actions[i],a=(item&65535)>>1,extra=item>>16;
                                int next=b+a%B+4*extra;
                                float gain=next>=goal?win:Math.Max(tail[goal-next],tab[offset+b+a-S*extra]);
                                if((item&1)!=0)gain-=penalty;
                                best=Math.Max(best,gain);
                            }
                            seen+=n;sum+=n*best;
                        }
                        tab[offset+k*B+b]=(float)((sum+(z.total-seen)*bust)/z.total);
                    }
                }
            }
        }
        internal void Train(Job j){
            var g=new Gear(3,2,Dice,new[]{21,28},1,-1);
            var start=new float[2,H,Q];
            var all=new float[2*H*4*Q*S];
            var tasks=new ParallelOptions{MaxDegreeOfParallelism=9};
            for(int stage=1;stage>=0;stage--){
                Moves[][] edges=new Moves[4][];
                for(int ep=0;ep<4;ep++)edges[ep]=new Moves[V*M];
                Parallel.For(0,16,tasks,k=>{
                    int e=k%4,v=k/4;
                    for(int hot=0;hot<=1;hot++)
                    for(int mask=1;mask<64;mask++){
                        int ix=Pack(mask,hot)+v*M;
                        edges[e][ix]??=Edges(g,stage,e==3?6:e+2,v,mask,hot);
                    }
                });
                Console.WriteLine($"elixir stage {stage} prepared");
                for(int h=1;h<=7;h++){
                    float[] tail=After(j,stage,h,start);
                    float penalty=.012f*tail[0];
                    // Emerald hits read the previous target bin, so solve q in order.
                    Parallel.For(0,4,tasks,e=>{
                        for(int q=1;q<=19;q++)
                            Solve(all,Addr(stage,h,e,q),q*4,edges[e],tail,penalty);
                    });
                    for(int q=1;q<=19;q++)for(int e=0;e<4;e++)
                        start[stage,h,q]+=all[Addr(stage,h,e,q)+B*Pack(63,0)]/4;
                    Console.WriteLine($"stage {stage} health {h} model {start[stage,h,19]:P2}");
                }
            }
            using var output=new GZipStream(File.Create(Filename),CompressionLevel.Optimal);
            using var writer=new BinaryWriter(output);
            writer.Write(0x60406);
            foreach(var val in all)writer.Write((ushort)Math.Clamp((int)Math.Round(val*65535),0,65535));
        }
    }
}
}
