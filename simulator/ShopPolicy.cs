using System;
using System.IO;
using System.IO.Compression;

namespace DuelLab {
public static partial class Lab {
    // Match-specific win probabilities. Kept separate from the in-game advice process.
    sealed partial class ShopPlan {
        readonly int RB,RT,RH,RM,rule,tag,blocks;
        readonly int[] dice,items;
        readonly Lazy<ushort[]> play;
        readonly bool drain;
        internal ShopPlan(int weather,string dir){
            rule=weather;
            drain=weather==40102;
            if(drain){
                RB=211;RT=27;RH=11;RM=73;tag=0x60102;blocks=2;
                dice=new[]{9,10,10,33,33,11};items=new[]{21,26,27};
            }else if(rule==40408){
                RB=101;RT=15;RH=13;RM=97;tag=0x60408;blocks=6;
                dice=new[]{9,10,10,33,38,39};items=new[]{21,28};
            }else throw new InvalidDataException("unexpected stage");
            play=new Lazy<ushort[]>(()=>Load(Path.Combine(dir,$"shop-{rule}.bin.gz")));
        }
        ushort[] Load(string filename){
            using var src=new GZipStream(File.OpenRead(filename),CompressionMode.Decompress);
            using var data=new BinaryReader(src);
            if(data.ReadInt32()!=tag)throw new InvalidDataException("wrong policy table");
            var values=new ushort[blocks*RH*RT*RM*RB];
            for(int i=0;i<values.Length;i++)values[i]=data.ReadUInt16();
            return values;
        }
        int Base(int hp,int target,int state=0)=>((hp*RT+target)*RM+state)*RB;
        int Pack(int mask,int hot){
            if(drain)return Lab.Pack(mask,hot);
            return 1+(mask&1)+2*Count(mask&6)+6*(mask>>3)+(hot>0?48:0);
        }
        void Bind(Gear g){
            if(g.core!=4 || g.level!=(drain?3:2) || g.n!=6 || g.items!=new Gear(4,g.level,dice,items,1,-1).items)
                throw new InvalidDataException("unexpected equipment");
            Lab.MapDeck(g,dice);
            if(g.map==null)throw new InvalidDataException("unexpected dice");
        }
        int StageBlock(int round,int stage)=>((round==1?0:round%2==0?2:4)+stage)*RH*RT*RM*RB;
        int Target(int q,int mode){
            if(!drain)return mode==1?(q*100+34)/85:q;
            int needed=mode==1?(q*100+50)/110:q;
            return needed>1200?Math.Max(1201,(10*needed+10)/11):needed;
        }
        internal double ChooseMove(Gear g,int bits,int hot,int points,int hp,int enemy,int round,
                                   int stage,int heal,int kept,out bool roll){
            if(g.map==null)Bind(g);
            int mode=drain?(round<=2?1:0):round%2;
            int h=drain?Math.Clamp((hp+325)/650,2,round==1?10:round==2?9:8):Math.Clamp((hp+225)/450,1,12);
            int step=drain?200:150;
            int q=Math.Clamp((enemy+step/2)/step,1,RT-1);
            int goal=Target(q*step,mode);
            int b=Math.Clamp((points+goal-Target(enemy,mode)+12)/25,0,(goal-1)/25);
            int start=(drain?mode*RH*RT*RM*RB:StageBlock(round,stage))+Base(h,q)+b;
            int m=Pack(bits==0?63:g.map[bits],bits==0?1:hot);
            var z=play.Value;
            int a=z[start],c=z[start+m*RB];
            roll=c>a;
            double value=Math.Max(a,c);
            if(drain)value*=.1;
            else value+=(1-value/65535.0)*Math.Min(heal,5400-hp)*36;
            return value+(roll?0:.001)-kept*.00001;
        }
    }
    public static void ShopPath(string dir){
        var attrition=new ShopPlan(40102,dir);
        var joyce=new ShopPlan(40408,dir);
        ElixirPlan.Filename=Path.Combine(dir,"shop-40406.bin.gz");
        OfflinePolicy=(Gear g,int rule,int bits,in Turn t,int bank,int hp,int enemy,int round,int stage,
                       int heal,int kept,int vials,int cost,out bool roll)=>{
            if(rule==40406)
                return ElixirPlan.Decide(g,bits,in t,bank,hp,enemy,stage,vials,cost,kept,out roll);
            var plan=rule==40102?attrition:rule==40408?joyce:throw new InvalidDataException("unknown weather");
            return plan.ChooseMove(g,bits,t.hot,bank,hp,enemy,round,stage,heal,kept,out roll);
        };
    }
}
}
