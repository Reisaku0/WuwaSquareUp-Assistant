using System;
using System.IO;
using System.IO.Compression;
using System.Collections.Generic;
using System.Threading.Tasks;

namespace DuelLab {
public static partial class Lab {
    // Grayfoot. Each legal selection costs 200 HP. Each qualifying lead
    // die heals 100. Include this net change before evaluating a reroll.
    sealed class GrayPlan {
        const int H=70,Q=30,M=97,B=214;
        internal static string Filename;
        static readonly int[] Dice={9,39,39,4,11,13};
        static int Pos(int h,int q)=>((q*H+h)*M)*B;
        static int Mask(int bits,int hot)=>1+(bits&1)+2*Count(bits&6)+6*(bits>>3)+(hot>0?48:0);
        static int Goal(int gap)=>gap>1200?Math.Max(1201,(gap*10+10)/11):gap;
        static readonly Lazy<ushort[]> play=new Lazy<ushort[]>(Load);
        static ushort[] Load(){
            using var src=new GZipStream(File.OpenRead(Filename),CompressionMode.Decompress);
            using var data=new BinaryReader(src);
            if(data.ReadInt32()!=0x60207)throw new InvalidDataException("unexpected fatigue table");
            var values=new ushort[H*Q*M*B];
            for(int i=0;i<values.Length;i++)values[i]=data.ReadUInt16();
            return values;
        }
        internal static double Decide(Gear g,int bits,in Turn t,int points,int hp,int enemy,int heal,int kept,out bool roll){
            if(g.map==null){
                if(g.core!=4||g.n!=6||g.level!=3||g.items!=((1UL<<21)|(1UL<<26)|(1UL<<28)))throw new InvalidDataException();
                MapDeck(g,Dice);
                if(g.map==null)throw new InvalidDataException();
            }
            int q=Math.Clamp((enemy+100)/200,1,29);
            int h=Math.Clamp((hp-200+heal+50)/100,1,69);
            int bank=Math.Clamp((points+Goal(q*200)-Goal(enemy)+12)/25,0,(Goal(q*200)-1)/25);
            int state=Mask(bits==0?63:g.map[bits],bits==0?1:t.hot);
            var z=play.Value;
            int i=Pos(h,q)+bank;
            double stop=z[i],more=z[i+state*B];
            if(h<=2)more=-1;
            roll=more>stop;
            return Math.Max(stop,more)+(roll?0:.001)-kept*.00001;
        }
        sealed class RollSet{
            internal int[] edges,ends,count;
            internal int samples;
        }
        static RollSet Edges(Gear g,int mask,int hot){
            var rng=new RandomStream(293615967214UL+(ulong)(231*mask+hot*183));
            var freq=new Dictionary<string,int>();
            var p=new Fighter(g,6500);var q=new Fighter(g,5800);
            var t=new Turn{hot=hot};
            int n=Count(mask) switch{1=>600,2=>1300,3=>2300,4=>3300,5=>5600,_=>13300};
            int[] f=new int[6];
            Move[] moves=new Move[64];
            char[] a=new char[64];
            for(int x=0;x<n;x++){
                int yellow=0,sz=0;
                Array.Clear(f);Array.Clear(moves);
                Draw(g,f,mask,ref t,ref p,40207,ref rng,ref yellow);
                Choose(p,q,f,mask,t,40207,0,1,6,true,0,null,moves);
                for(int m=mask;m!=0;m=(m-1)&mask){
                    if(moves[m].mask==0)continue;
                    int dest=Mask(mask==m?63:mask^m,mask==m?1:hot);
                    int score=Math.Min(B-1,(moves[m].value+30+12)/25);
                    a[sz++]=(char)(((2-moves[m].heal/100)*M+dest)*B+score);
                }
                if(sz==0)continue;
                var key=new string(a,0,sz);
                freq.TryGetValue(key,out int f0);freq[key]=f0+1;
            }
            var edges=new List<int>();var counts=new List<int>();var ends=new List<int>{0};
            foreach(var kv in freq){
                counts.Add(kv.Value);
                foreach(char c in kv.Key)edges.Add(c);
                ends.Add(edges.Count);
            }
            return new RollSet{edges=edges.ToArray(),ends=ends.ToArray(),count=counts.ToArray(),samples=n};
        }
        struct Bin {internal int delta,h;internal double weight;}
        static Bin[] OpponentTurn(Job j,Gear g,int hp){
            var rng=new RandomStream(2130481473932UL+(ulong)hp*947UL);
            var res=new Result();
            const int n=7500;
            var hist=new Dictionary<(int,int),int>();
            for(int sc=0;sc<3;sc++){
                var opp=Opponent(j,sc,0);
                for(int i=0;i<n;i++){
                    var p=new Fighter(g,6500){hp=hp*100};
                    var q=new Fighter(opp,5800);
                    Act(ref q,ref p,40207,0,1,false,ref rng,res,sc);
                    int d=(5800-q.hp)/200;
                    var key=(d,p.hp<=0?0:Math.Max(1,(p.hp+50)/100));
                    hist.TryGetValue(key,out int count);hist[key]=count+1;
                }
            }
            var list=new List<Bin>();
            foreach(var kv in hist)list.Add(new Bin{delta=kv.Key.Item1,h=kv.Key.Item2,weight=kv.Value/(3.0*n)});
            return list.ToArray();
        }
        internal static void Train(Job j,string file){
            var g=new Gear(4,3,Dice,new[]{21,26,28},1,-1);
            var rolls=new RollSet[M];var hist=new Bin[H][];
            for(int hot=0;hot<=1;hot++)for(int mask=1;mask<=63;mask++)
                rolls[Mask(mask,hot)]??=Edges(g,mask,hot);
            var all=new float[H*Q*M*B];
            var after=new float[H,Q];var full=Mask(63,0);
            var threads=new ParallelOptions{MaxDegreeOfParallelism=9};
            Parallel.For(1,H,threads,h=>hist[h]=OpponentTurn(j,g,h));
            for(int q=1;q<Q;q++){
                int goal=(Goal(q*200)+24)/25;
                for(int h=1;h<H;h++){
                    double prob=0;
                    foreach(Bin y in hist[h]){
                        if(y.delta>=q)prob+=y.weight;
                        else if(y.h>0){
                            int lower=Math.Max(0,q-Math.Max(1,y.delta));
                            prob+=y.weight*(lower==0?1:all[Pos(y.h,lower)+B*full]);
                        }
                    }
                    after[h,q]=(float)prob;
                    after[h,0]=after[h,1];
                    for(int b=0;b<goal;b++){
                        int paid=25*b;
                        int left=q*200-paid-ShopPoints(g,paid);
                        int lo=Math.Max(0,left/200),hi=Math.Min(q,lo+1);
                        all[Pos(h,q)+b]=left<=0?1:after[h,lo]+(after[h,hi]-after[h,lo])*(left%200)/200f;
                    }
                }
                for(int b=goal-1;b>=0;b--){
                    int bank=b;
                    Parallel.For(1,H,threads,h=>{
                        int offset=Pos(h,q)+bank;
                        for(int k=1;k<M;k++){
                            var z=rolls[k];if(z==null)continue;
                            double sum=0;int seen=0;
                            for(int r=0;r<z.count.Length;r++){
                                int n=z.count[r];float best=0;
                                if(h>2)for(int i=z.ends[r];i<z.ends[r+1];i++){
                                    int a=z.edges[i],points=a%B;
                                    if(bank+points>=goal){best=1;break;}
                                    int suffix=a%(M*B);
                                    int row=offset-(a/(M*B))*M*B;
                                    best=Math.Max(best,Math.Max(all[row+points],all[row+suffix]));
                                }
                                seen+=n;sum+=n*best;
                            }
                            all[offset+k*B]=(float)((sum+(z.samples-seen)*after[h,q])/z.samples);
                        }
                    });
                }
                Console.WriteLine($"gray {q} {all[Pos(69,q)+B*full]:P2}");
            }
            using var output=new GZipStream(File.Create(file),CompressionLevel.Optimal);
            using var writer=new BinaryWriter(output);
            writer.Write(0x60207);
            foreach(var val in all)writer.Write((ushort)Math.Clamp((int)Math.Round(val*65535),0,65535));
        }
    }
}
}
