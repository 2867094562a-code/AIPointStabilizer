package studio.aipoint.mobile;
import java.util.*;

// Tracks from a selectable reference frame using robust local block motion and a color landmark.
// Per-frame descriptors are compact hue maps, not full RGB video frames.
final class Product {
    final int w,h;
    final ArrayList<byte[]> hues=new ArrayList<>();
    final ArrayList<ArrayList<double[]>> matches=new ArrayList<>();
    double[][] centers;
    double[] roi;
    double quality;
    boolean lid;
    int[] queue,seen;int mark;
    Product(int w,int h){this.w=w;this.h=h;}
    void add(int[] pixels, ArrayList<double[]> flow){
        byte[] bins=new byte[w*h];
        for(int i=0;i<bins.length;i++){
            int x=pixels[i],r=x>>16&255,g=x>>8&255,b=x&255;
            int hi=Math.max(r,Math.max(g,b)),delta=hi-Math.min(r,Math.min(g,b));
            if(hi<26||delta<9||delta*100<hi*17){bins[i]=-1;continue;}
            int a=hi==r?10*(g-b)/delta:hi==g?20+10*(b-r)/delta:40+10*(r-g)/delta;
            bins[i]=(byte)((a+60)%60);
        }
        hues.add(bins);matches.add(flow);
    }
    static int diff(int a,int b){int d=Math.abs(a-b);return Math.min(d,60-d);}
    static double clip(double a,double max){return Math.max(0,Math.min(a,max));}
    static double median(double[] p,int n){Arrays.sort(p,0,n);return p[n/2];}
    double[] anchor(byte[] color,double u,double v,double rw,double rh,int hue){
        int[] xs=new int[w],ys=new int[h];int n=0;
        if(lid){
            // Separate the lid from a label or a second similarly colored object.
            if(queue==null){queue=new int[w*h];seen=new int[w*h];}
            mark++;
            int minX=(int)Math.max(0,u-rw*.84),maxX=(int)Math.min(w,u+rw*.84);
            int minY=(int)Math.max(0,v-rh*.79),maxY=(int)Math.min(h,v+rh*.79);
            double best=0;double[] result=null;
            for(int y=minY;y<maxY;y++)for(int x=minX;x<maxX;x++){
                int id=y*w+x;
                if(seen[id]==mark||color[id]<0||diff(color[id],hue)>4)continue;
                int head=0,tail=1;queue[0]=id;seen[id]=mark;
                int l=x,t=y,r=x,b=y;
                while(head<tail){
                    int k=queue[head++],a=k%w,z=k/w;
                    l=Math.min(a,l);r=Math.max(a,r);t=Math.min(t,z);b=Math.max(b,z);
                    for(int j=Math.max(minY,z-2);j<=Math.min(maxY-1,z+2);j++)
                        for(int i=Math.max(minX,a-2);i<=Math.min(maxX-1,a+2);i++){
                            int o=j*w+i;
                            if(seen[o]!=mark && color[o]>=0 && diff(color[o],hue)<=4){
                                seen[o]=mark;queue[tail++]=o;
                            }
                        }
                }
                if(tail<12||r-l<rw*.27||b-t<rh*.13||r-l<(b-t)*1.12)continue;
                double cx=(l+r+1)*.5,cy=(t+b+1)*.5;
                double score=tail/(1+5*Math.hypot((cx-u)/rw,(cy-v)/rh));
                if(score>best){
                    Arrays.fill(xs,0);Arrays.fill(ys,0);
                    for(int k=0;k<tail;k++){xs[queue[k]%w]++;ys[queue[k]/w]++;}
                    result=new double[]{.55*cx+.45*mid(xs,tail),.55*cy+.45*mid(ys,tail),tail};
                    best=score;
                }
            }
            return result;
        }
        int x0=(int)Math.max(0,u-rw*.64),x1=(int)Math.min(w,u+rw*.64);
        int y0=(int)Math.max(0,v-rh*.63),y1=(int)Math.min(h,v+rh*.63);
        for(int y=y0;y<y1;y++)for(int x=x0;x<x1;x++){
            int bin=color[y*w+x];
            if(bin>=0&&diff(bin,hue)<=5){xs[x]++;ys[y]++;n++;}
        }
        if(n<Math.max(12,rw*rh*.042))return null;
        return new double[]{mid(xs,n),mid(ys,n),n};
    }
    static double mid(int[] hist,int total){
        int low=-1,high=0,sum=0;
        for(int i=0;i<hist.length;i++){
            sum+=hist[i];
            if(low<0 && sum>.055*total)low=i;
            if(sum>.945*total){high=i;break;}
        }
        return (low+high+1)*.5;
    }
    void track(double[] rect,boolean lid){track(rect,lid,0);}
    void track(double[] rect,boolean lid,int start){
        if(start<0||start>=hues.size())throw new IllegalArgumentException("参考帧无效");
        roi=rect.clone();
        if(lid&&roi[3]*h>roi[2]*w*.76){
            roi[0]+=roi[2]*.035;roi[2]*=.82;
            roi[3]=Math.min(roi[3],roi[2]*w/h*.69);
        }
        this.lid=lid||roi[2]*w>1.36*roi[3]*h;
        double rw=Math.max(9,roi[2]*w),rh=Math.max(9,roi[3]*h);
        double u=w*(roi[0]+roi[2]/2),v=h*(roi[1]+roi[3]/2);
        byte[] first=hues.get(start);int[] hist=new int[60];
        for(int y=(int)Math.max(0,v-rh*.45);y<Math.min(h,v+rh*.45);y++)
            for(int x=(int)Math.max(0,u-rw*.45);x<Math.min(w,u+rw*.45);x++){
                int b=first[y*w+x];if(b>=0)for(int j=-3;j<=3;j++)hist[(b+j+60)%60]++;
            }
        int hue=0;
        for(int i=1;i<60;i++)if(hist[i]>hist[hue])hue=i;
        double[] ref=anchor(first,u,v,rw,rh,hue);
        boolean color=ref!=null&&hist[hue]>.048*rw*rh;
        double ux=color?ref[0]-u:0,uy=color?ref[1]-v:0;
        int n=hues.size(),ok=0;
        centers=new double[n][2];double[] px=new double[1024],py=new double[1024];
        for(int step=0;step<n;step++){
            boolean reverse=step>=n-start;
            int i=reverse?n-1-step:start+step;
            if(step==n-start){u=centers[start][0];v=centers[start][1];}
            int count=0;
            if(i!=start){
                for(double[] point:matches.get(reverse?i+1:i)){
                    double x=point[0]+(reverse?point[2]:0),y=point[1]+(reverse?point[3]:0);
                    if(Math.abs(x+w*.5-u)<rw*.53&&Math.abs(y+h*.5-v)<rh*.53&&count<px.length){
                        px[count]=reverse?-point[2]:point[2];py[count++]=reverse?-point[3]:point[3];
                    }
                }
                if(count>0){u+=median(px,count);v+=median(py,count);}
            }
            double[] pos=color?anchor(hues.get(i),u+ux,v+uy,rw,rh,hue):null;
            if(pos!=null&&pos[2]>ref[2]*.27&&pos[2]<ref[2]*4.0&&
                Math.abs(pos[0]-u-ux)<rw*.32&&Math.abs(pos[1]-v-uy)<rh*.38){
                double gain=this.lid?.97:.48;
                u+=gain*(pos[0]-u-ux);v+=gain*(pos[1]-v-uy);ok++;
            }else if(count>=3)ok++;
            u=clip(u,w);v=clip(v,h);centers[i][0]=u;centers[i][1]=v;
        }
        quality=(double)ok/n;
    }
    double[][] lock(double[][] data,int strength){
        if(centers==null||strength==0)return data;
        double[] lo={w,h},hi={0,0};
        for(double[] c:centers)for(int a=0;a<2;a++){
            lo[a]=Math.min(lo[a],c[a]);hi[a]=Math.max(hi[a],c[a]);
        }
        double gain=1-Math.pow(1-strength*.01,2);
        double crop=1+Math.min(.305,Math.max(.052,Math.max((hi[0]-lo[0])/w,(hi[1]-lo[1])/h)*1.24+.05))*gain;
        double x=(lo[0]+hi[0])*.5/w-.5,y=(lo[1]+hi[1])*.5/h-.5;
        double mean=0;for(double[] a:data)mean+=Math.log(a[3])/data.length;
        // Keep positions stable at the crop limit. A small nonlinear guard
        // band is allowed on curved products, never on box edges.
        double extra=lid?.063:0;
        double[][] need=new double[data.length][2];
        for(int i=0;i<data.length;i++){
            double[] a=data[i];double z=crop*Math.exp(Motion.limit(Math.log(a[3])-mean,.028));
            double r=a[2]*(lid?.32:.6),cs=Math.cos(r),sn=Math.sin(r);
            double u=centers[i][0]/w-.5,v=centers[i][1]/h-.5;
            a[0]=gain*z*(x-cs*u+sn*v*h/w);
            a[1]=gain*z*(y-cs*v-sn*u*w/h);
            a[2]=r;a[3]=z;
            double ratio=Math.max((double)h/w,(double)w/h);
            double max=Math.max(0,(z-1-Math.abs(r)*ratio)*.5/(1+ratio*Math.abs(r))-.002+extra);
            for(int j=0;j<2;j++)need[i][j]=a[j]-Motion.limit(a[j],max);
        }
        for(int i=0;i<data.length;i++){
            double[] a=data[i];double ratio=Math.max((double)h/w,(double)w/h);
            double max=Math.max(0,(a[3]-1-Math.abs(a[2])*ratio)*.5/(1+ratio*Math.abs(a[2]))-.002+extra);
            for(int j=0;j<2;j++){
                double plus=0,minus=0;
                for(int k=Math.max(0,i-25);k<=Math.min(data.length-1,i+25);k++){
                    double wt=.5+.5*Math.cos(Math.PI*(k-i)/26);
                    plus=Math.max(plus,wt*need[k][j]);minus=Math.min(minus,wt*need[k][j]);
                }
                a[j]=Motion.limit(a[j]-plus-minus,max);
            }
        }
        // Suppress one-frame colour/scale glitches without losing the faster pan.
        // Use a symmetric filter so that corrections stay aligned with the footage.
        double[][] out=new double[data.length][4];
        for(int i=0;i<data.length;i++)for(int j=0;j<4;j++){
            int radius=j==3?3:j==2?2:1;
            double sum=0,weight=0;
            for(int k=Math.max(0,i-radius);k<=Math.min(data.length-1,i+radius);k++){
                double d=(k-i)/(double)radius;
                double w=Math.exp(-1.3*d*d);
                sum+=w*data[k][j];weight+=w;
            }
            out[i][j]=sum/weight;
        }
        return out;
    }
}
