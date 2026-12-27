package studio.aipoint.mobile;
import java.util.*;

// Tracks from a selectable reference frame using robust local block motion and a color landmark.
// Per-frame descriptors are compact hue maps and quarter-size luminance maps, not full RGB video frames.
final class Product {
    final int w,h,stride;
    final ArrayList<byte[]> luma=new ArrayList<>();
    final ArrayList<byte[]> hues=new ArrayList<>();
    final ArrayList<ArrayList<double[]>> matches=new ArrayList<>();
    double[][] centers,measured,rim;
    Lid ellipse;
    double[] roi;
    double quality,lidX,lidY;
    boolean lid,preferCap;
    int reference,trackedLo,trackedHi;
    int[] queue,seen;int mark;
    Product(int w,int h){this.w=w;this.h=h;stride=(w+1)/2;}
    void add(int[] pixels, ArrayList<double[]> flow){
        byte[] bins=new byte[w*h],gray=new byte[stride*((h+1)/2)];
        for(int i=0;i<bins.length;i++){
            int x=pixels[i],r=x>>16&255,g=x>>8&255,b=x&255;
            if((i%w%2)==0&&(i/w%2)==0)gray[(i/w/2)*stride+(i%w)/2]=(byte)((r+2*g+b)/4);
            int hi=Math.max(r,Math.max(g,b)),delta=hi-Math.min(r,Math.min(g,b));
            if(hi<26||delta<9||delta*100<hi*17){bins[i]=-1;continue;}
            int a=hi==r?10*(g-b)/delta:hi==g?20+10*(b-r)/delta:40+10*(r-g)/delta;
            bins[i]=(byte)((a+60)%60+(delta*100<hi*26?60:0));
        }
        luma.add(gray);hues.add(bins);matches.add(flow);
    }
    static int diff(int a,int b){int d=Math.abs(a%60-b);return Math.min(d,60-d);}
    static double clip(double a,double max){return Math.max(0,Math.min(a,max));}
    static double median(double[] p,int n){Arrays.sort(p,0,n);return p[n/2];}
    double[] anchor(byte[] color,double u,double v,double rw,double rh,int hue,boolean compact){
        int[] xs=new int[w],ys=new int[h];int n=0;
        if(compact){
            // Separate the lid from a label or a second similarly colored object.
            if(queue==null){queue=new int[w*h];seen=new int[w*h];}
            mark++;
            int minX=(int)Math.max(0,u-rw*.84),maxX=(int)Math.min(w,u+rw*.84);
            int minY=(int)Math.max(0,v-rh*.79),maxY=(int)Math.min(h,v+rh*.79);
            double best=0;double[] result=null;
            for(int y=minY;y<maxY;y++)for(int x=minX;x<maxX;x++){
                int id=y*w+x;
                if(seen[id]==mark||color[id]<0||color[id]>=60||diff(color[id],hue)>4)continue;
                int head=0,tail=1;queue[0]=id;seen[id]=mark;
                int l=x,t=y,r=x,b=y;
                while(head<tail){
                    int k=queue[head++],a=k%w,z=k/w;
                    l=Math.min(a,l);r=Math.max(a,r);t=Math.min(t,z);b=Math.max(b,z);
                    for(int j=Math.max(minY,z-2);j<=Math.min(maxY-1,z+2);j++)
                        for(int i=Math.max(minX,a-2);i<=Math.min(maxX-1,a+2);i++){
                            int o=j*w+i;
                            if(seen[o]!=mark && color[o]>=0 && color[o]<60 && diff(color[o],hue)<=4){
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
                    result=new double[]{.55*cx+.45*mid(xs,tail),.55*cy+.45*mid(ys,tail),tail,r-l+1,b-t+1};
                    if(l>minX&&r<maxX-1&&t>minY&&b<maxY-1){
                        if(ellipse==null)ellipse=new Lid(w);
                        result=ellipse.fit(result,queue,tail,l,r,t,b);
                    }
                    best=score;
                }
            }
            return result;
        }
        // Accumulate only substantial components. Discard isolated background
        // pixels even when the user draws a loose box around the whole product.
        if(queue==null){queue=new int[w*h];seen=new int[w*h];}
        mark++;
        int x0=(int)Math.max(0,u-rw*.73),x1=(int)Math.min(w,u+rw*.73);
        int y0=(int)Math.max(0,v-rh*.64),y1=(int)Math.min(h,v+rh*.64);
        for(int y=y0;y<y1;y++)for(int x=x0;x<x1;x++){
            int id=y*w+x;
            if(seen[id]==mark||color[id]<0||diff(color[id],hue)>4)continue;
            int head=0,tail=1;queue[0]=id;seen[id]=mark;
            double cx=0,cy=0;
            while(head<tail){
                int k=queue[head++],a=k%w,z=k/w;cx+=a;cy+=z;
                for(int j=Math.max(y0,z-1);j<=Math.min(y1-1,z+1);j++)
                    for(int i=Math.max(x0,a-1);i<=Math.min(x1-1,a+1);i++){
                        int o=j*w+i;
                        if(seen[o]!=mark&&color[o]>=0&&diff(color[o],hue)<=4){
                            seen[o]=mark;queue[tail++]=o;
                        }
                    }
            }
            if(tail<Math.max(7,rw*rh*.024)||Math.hypot((cx/tail-u)/rw,(cy/tail-v)/rh)>.52)continue;
            for(int k=0;k<tail;k++){xs[queue[k]%w]++;ys[queue[k]/w]++;}n+=tail;
        }
        if(n<Math.max(12,rw*rh*.042))return null;
        int l=edge(xs,n,.018),r=edge(xs,n,.982),t=edge(ys,n,.018),b=edge(ys,n,.982);
        return new double[]{(l+r+1)*.5,(t+b+1)*.5,n,r-l+1,b-t+1};
    }
    static int edge(int[] hist,int n,double fraction){
        int sum=0;
        for(int i=0;i<hist.length;i++)if((sum+=hist[i])>fraction*n)return i;
        return hist.length-1;
    }
    static double mid(int[] hist,int n){return (1+edge(hist,n,.045)+edge(hist,n,.955))*.5;}
    // Penalize colors shared with the background immediately outside the selection.
    int peak(byte[] bins,double u,double v,double rw,double rh,boolean top){
        double[] inside=new double[60],ring=new double[60];
        for(int y=(int)Math.max(0,v-rh*.7);y<Math.min(h,v+rh*.7);y++)
            for(int x=(int)Math.max(0,u-rw*.7);x<Math.min(w,u+rw*.7);x++){
                int c=bins[y*w+x];
                if(c<0)continue;
                boolean in=Math.abs(x+.5-u)<rw*.5&&Math.abs(y+.5-v)<rh*.5;
                if(top&&in&&y+.5>v-.04*rh)continue;
                for(int j=-3;j<=3;j++)(in?inside:ring)[(c+j+60)%60]+=(4-Math.abs(j))*(c<60?1:.32);
            }
        int hue=-1;double score=.07*rw*rh;
        for(int i=0;i<60;i++){
            double weight=inside[i]/(1+ring[i]/(rw*rh*.24));
            if(weight>score){hue=i;score=weight;}
        }
        return hue;
    }
    // Sparse normalized correlation for neutral packaging or temporary loss of color.
    final class Patch {
        final int[] offset=new int[81];
        final double[] pattern=new double[81];
        int n,rx,ry;
        double energy;
        Patch(byte[] gray,double u,double v,double rw,double rh){
            int x=(int)Math.round(u/2),y=(int)Math.round(v/2);
            rx=(int)Math.max(2,Math.round(rw*.17));ry=(int)Math.max(2,Math.round(rh*.17));
            double mean=0;
            for(int j=-4;j<=4;j++)for(int i=-4;i<=4;i++){
                int dx=(int)Math.round(i*rx*.25),dy=(int)Math.round(j*ry*.25);
                if(x+dx<0||x+dx>=stride||y+dy<0||y+dy>=(h+1)/2)continue;
                offset[n]=dx+dy*stride;
                mean+=pattern[n]=gray[x+y*stride+offset[n]]&255;n++;
            }
            for(int k=0;k<n;k++){pattern[k]-=mean/n;energy+=pattern[k]*pattern[k];}
        }
        double[] find(byte[] gray,double u,double v,int lost){
            if(n<20||energy<n*81)return null;
            int cx=(int)Math.round(u/2),cy=(int)Math.round(v/2);
            int radius=Math.min(12,4+lost);
            double best=.74;double[] hit=null;
            for(int y=Math.max(ry,cy-radius);y<=Math.min((h-1)/2-ry,cy+radius);y++)
                for(int x=Math.max(rx,cx-radius);x<=Math.min(stride-1-rx,cx+radius);x++){
                    double dot=0,sum=0,ss=0;
                    for(int k=0;k<n;k++){
                        int g=gray[y*stride+x+offset[k]]&255;
                        dot+=g*pattern[k];sum+=g;ss+=g*g;
                    }
                    double corr=dot/Math.sqrt(energy*Math.max(1,ss-sum*sum/n))-.006*Math.hypot(x-cx,y-cy);
                    if(corr>best){best=corr;hit=new double[]{x*2,y*2};}
                }
            return hit;
        }
    }
    void track(double[] rect,boolean lid){track(rect,lid,0);}
    void track(double[] rect,boolean preferCap,int start){
        track(rect,preferCap,start,0,hues.size());
    }
    void track(double[] rect,boolean preferCap,int start,int lo,int hi){
        if(lo<0||hi>hues.size()||start<lo||start>=hi)throw new IllegalArgumentException("参考帧不在片段内");
        double[] box=rect.clone();
        double rw=box[2]*w,rh=box[3]*h;
        if(!(rw>=6&&rh>=6&&box[0]>=0&&box[1]>=0&&box[0]+box[2]<=1.00001&&box[1]+box[3]<=1.00001))
            throw new IllegalArgumentException("选框太小或超出画面");
        double u=w*(box[0]+box[2]/2),v=h*(box[1]+box[3]/2);
        byte[] first=hues.get(start);
        boolean compact=rw>1.36*rh,cap=false;
        int hue=peak(first,u,v,rw,rh,false);
        double[] ref=null;
        // Find a strong upper landmark without changing the selected box or pivot.
        if(rh>.85*rw||preferCap){
            int c=peak(first,u,v-.095*rh,rw,rh*.78,true);
            double[] top=c<0?null:anchor(first,u,v-.28*rh,rw,rh*.48,c,true);
            int lower=0;
            if(top!=null)for(int y=(int)v;y<Math.min(h,v+rh*.5);y++)
                for(int x=(int)Math.max(0,u-rw*.5);x<Math.min(w,u+rw*.5);x++)
                    if(first[y*w+x]>=0&&diff(first[y*w+x],c)<=4)lower++;
            // Do not promote a stripe that spills out of the selection or
            // continues down the packaging into a separate lid.
            if(top!=null&&lower<top[2]*.45&&top[3]<=rw+1&&top[3]>rw*.33&&top[3]>1.48*top[4]&&top[4]<rh*.41&&
                top[2]>.022*rw*rh&&top[1]+top[4]*.45<v-.04*rh&&Math.abs(top[0]-u)<.26*rw){
                cap=compact=true;ref=top;hue=c;
            }
        }
        if(ref==null&&hue>=0)ref=anchor(first,u,v,rw,rh,hue,compact);
        if(ref!=null&&(ref[2]<rw*rh*(cap?.02:.055)||Math.abs(ref[0]-u)>rw*.43||Math.abs(ref[1]-v)>rh*(cap?.55:.49)))ref=null;
        double ox=ref==null?0:ref[0]-u,oy=ref==null?0:ref[1]-v;
        Patch patch=new Patch(luma.get(start),u,v,rw,rh);
        int n=hues.size(),ok=1;
        double[][] path=new double[n][],sizes=new double[n][];
        double[][] hits=ref!=null&&ref.length==9?new double[hi-lo][]:null;
        if(hits!=null)hits[start-lo]=ref;
        sizes[start]=new double[]{1,1};
        path[start]=new double[]{u,v,1,1,1};
        double[] px=new double[1024],py=new double[1024];
        for(int dir:new int[]{1,-1}){
            int lost=0;double vx=0,vy=0;
            for(int i=start+dir;i>=lo&&i<hi;i+=dir){
                double[] prev=path[i-dir];
                double sx=prev[2],sy=prev[3];
                int count=0;
                for(double[] p:matches.get(dir<0?i+1:i)){
                    double x=p[0]+w*.5+(dir<0?p[2]:0),y=p[1]+h*.5+(dir<0?p[3]:0);
                    if(Math.abs(x-prev[0])<rw*sx*.43&&Math.abs(y-prev[1])<rh*sy*.43&&count<px.length){
                        px[count]=dir*p[2];py[count++]=dir*p[3];
                    }
                }
                double dx=count>0?median(px,count):0,dy=count>0?median(py,count):0;
                boolean flow=count>=2&&Math.hypot((dx-vx)/rw,(dy-vy)/rh)<.45;
                double x=prev[0]+(flow?dx:vx*.75),y=prev[1]+(flow?dy:vy*.75);
                double grow=1+.07*Math.min(lost,6);
                double[] pos=ref==null?null:anchor(hues.get(i),x+ox,y+oy,rw*sx*grow,
                    (cap?Math.max(ref[4]*1.45,rh*.31):rh)*sy*grow,hue,compact);
                double trust=0;
                if(pos!=null&&pos[2]>ref[2]*.27&&pos[2]<ref[2]*4.8&&
                    pos[3]>.46*ref[3]&&pos[4]>.45*ref[4]&&pos[3]<2.65*ref[3]&&pos[4]<2.65*ref[4]&&
                    Math.hypot((pos[0]-x-ox)/rw,(pos[1]-y-oy)/rh)<.27+Math.min(lost*.04,.4)){
                    // Colour can fragment under flickering lights. Give local block
                    // motion priority while it still agrees across the selected area.
                    double gain=lost>0?1:flow&&count>=3?(compact?.56:.28):compact?.80:.42;
                    double bound=lost>0?Math.max(rw,rh):Math.max(1.5,.055*Math.min(rw,rh));
                    x+=Motion.limit(gain*(pos[0]-x-ox),bound);
                    y+=Motion.limit(gain*(pos[1]-y-oy),bound);trust=.94;
                    double zx=pos[3]/ref[3],zy=cap?zx:pos[4]/ref[4];
                    if(hits!=null&&pos.length==9)hits[i-lo]=pos;
                    sizes[i]=new double[]{zx,zy};
                    sx+=Motion.limit(.21*(zx-sx),.04);sy+=Motion.limit(.21*(zy-sy),.04);
                }else{
                    double[] hit=patch.find(luma.get(i),x,y,lost);
                    if(hit!=null){
                        double gain=lost>0||!flow?1:.35;
                        x+=gain*(hit[0]-x);y+=gain*(hit[1]-y);trust=.82;
                    }else if(flow&&ref==null&&lost==0)trust=.55;
                }
                if(trust>0){
                    vx=lost==0?.6*(x-prev[0])+.4*vx:0;vy=lost==0?.6*(y-prev[1])+.4*vy:0;
                    if(lost>0&&lost<=12)for(int j=1;j<=lost;j++){
                        double[] gap=path[i-dir*j],a=path[i-dir*(lost+1)];
                        gap[0]=x+(a[0]-x)*j/(lost+1);gap[1]=y+(a[1]-y)*j/(lost+1);
                    }
                    lost=0;ok++;
                }else{
                    x=prev[0]+.75*vx;y=prev[1]+.75*vy;vx*=.68;vy*=.68;lost++;
                }
                path[i]=new double[]{clip(x,w),clip(y,h),sx,sy,trust};
            }
        }
        // Extend boundary values for interpolation without observing discarded frames.
        Arrays.fill(path,0,lo,path[lo]);
        Arrays.fill(path,hi,n,path[hi-1]);
        reference=start;trackedLo=lo;trackedHi=hi;this.preferCap=preferCap;
        lidX=cap?ox:0;lidY=cap?oy:0;
        roi=box;lid=compact;quality=(double)ok/(hi-lo);centers=path;measured=sizes;rim=hits;
    }
    // A depth estimate from the selected region, independent of global motion.
    // A rotating carton can widen without growing taller. Keep the common part
    // of both axes and use camera motion when the colour measurement is weak.
    double[] depth(Motion m,int lo,int hi){
        int n=hi-lo,r=Math.max(3,(int)Math.round(.46*m.rate));
        double[] global=new double[n],x=new double[n],y=new double[n],result=new double[n];
        double camera=lid?.22:.68;
        for(int i=0;i<n;i++){
            double[] p=m.path.get(lo+i),c=centers[lo+i];
            global[i]=camera*p[3]+(1-camera)*p[7];
            double[] raw=measured==null?null:measured[lo+i];
            x[i]=Math.log(Math.max(.1,raw==null?c[2]:raw[0]));
            y[i]=Math.log(Math.max(.1,raw==null?c[3]:raw[1]));
        }
        // Use raw measurements in a symmetric window. The running scale used for
        // the next search rectangle lags the image, especially at 24/30 Hz.
        int radius=Math.max(2,(int)Math.round(.09*m.rate));
        for(double[] axis:new double[][]{x,y}){
            double[] a=axis.clone();
            for(int i=1;i<n-1;i++){
                double mid=.5*(a[i-1]+a[i+1]);
                if(Math.abs(a[i]-mid)>Math.max(.045,Math.abs(a[i-1]-a[i+1])))a[i]=mid;
            }
            for(int i=0;i<n;i++)axis[i]=m.trend(a,i,radius,lo);
        }
        for(int i=0;i<n;i++){
            double dx=x[i]-m.trend(x,i,r,lo),dy=y[i]-m.trend(y,i,r,lo);
            double background=global[i]-m.trend(global,i,r,lo);
            double shared=Math.signum(dx)==Math.signum(dy)?Math.copySign(Math.min(Math.abs(dx),Math.abs(dy)),dx):0;
            double z=.5*(dx+dy),disagreement=Math.abs(dx-dy);
            double both=1-clip(disagreement/.016,1);
            z=both*z+(1-both)*shared;
            double blend=lid?.38:.24;
            if(!lid&&both>.65&&Math.abs(z)>.009&&Math.abs(background)<.003)blend=.82;
            if(Math.abs(z-background)>.035||centers[lo+i][4]<.88)blend=0;
            result[i]=background+blend*(z-background);
        }
        return result;
    }
    // Report the first sustained loss even if it is short compared with the clip.
    int lostAt(Motion m,int lo,int hi){
        if(centers==null)return -1;
        int start=-1;
        for(int i=lo;i<hi;i++){
            if(centers[i][4]>=.35)start=-1;
            else{
                if(start<0)start=i;
                if(m.elapsed(start,i+1)>.45)return start;
            }
        }
        return -1;
    }
    boolean weak(Motion m,int lo,int hi){
        return centers!=null&&(quality<.72||lostAt(m,lo,hi)>=0);
    }
    double[][] lidPath(Motion m,int lo,int hi){
        double[][] a=Lid.path(rim,reference-lo,m.rate);
        if(a==null)return null;
        int radius=Math.max(2,(int)Math.round(.48*m.rate));
        int denoise=Math.max(1,(int)Math.round(.035*m.rate));
        for(int j=2;j<=3;j++){
            double[] signal=new double[hi-lo];
            for(int i=0;i<signal.length;i++)signal[i]=m.trend(a[j],i,denoise,lo);
            for(int i=0;i<signal.length;i++)a[j][i]=signal[i]-m.trend(signal,i,radius,lo);
        }
        return a;
    }
    // Compare the frame-wide and centre block estimates before rotating a
    // rigid product. Parallax can otherwise turn a quiet shot into a wobble.
    double[] subjectRoll(Motion m,int lo,int hi){
        int n=hi-lo;
        int fine=Math.max(1,(int)Math.round(.06*m.rate));
        int slow=Math.max(fine+1,(int)Math.round(.42*m.rate));
        double[] wide=new double[n],center=new double[n],angle=new double[n];
        for(int i=0;i<n;i++){
            double[] p=m.path.get(lo+i);
            wide[i]=p[2];center[i]=p[6];
        }
        double energy=0,noise=0;
        for(int i=0;i<n;i++){
            double a=m.trend(wide,i,fine,lo)-m.trend(wide,i,slow,lo);
            double b=m.trend(center,i,fine,lo)-m.trend(center,i,slow,lo);
            angle[i]=.75*a+.25*b;
            energy+=angle[i]*angle[i];noise+=(a-b)*(a-b);
        }
        double signal=Math.sqrt(Math.max(0,energy-.6*noise)/n);
        double floor=Math.max(.0012,Math.min(.0035,1.6*Math.sqrt(noise/n)));
        double gain=clip((signal-floor)/.002,1);
        for(int i=0;i<n;i++)angle[i]*=gain;
        return angle;
    }
    private double depthRms(Motion m,int lo,int hi){
        double sum=0;
        double[][] fit=lidPath(m,lo,hi);
        for(double v:fit==null?depth(m,lo,hi):fit[3])sum+=v*v;
        return Math.sqrt(sum/(hi-lo));
    }
    int recommend(Motion m,int lo,int hi){
        int mode=m.recommend(lo,hi);
        if(centers==null||weak(m,lo,hi)||mode==Motion.IMPACT)return mode;
        return depthRms(m,lo,hi)>.006?5:4;
    }
    // The advisor gets an aggregate for the retained range, never ROI coordinates.
    String stats(Motion m,int lo,int hi){
        if(centers==null||lo!=trackedLo||hi!=trackedHi)return "";
        if(weak(m,lo,hi))return "。主体跟踪不稳定，请提示在清晰帧重新框选。";
        return String.format(Locale.ROOT,
            "。已框选，局部短时缩放均方根 %.3f%%，主体推荐 %s，优先保留已有锁定。",
            depthRms(m,lo,hi)*100,Motion.MODES[recommend(m,lo,hi)]);
    }
    double[][] solve(Motion motion,int mode,int strength,int lo,int hi){
        if(centers!=null&&(lo!=trackedLo||hi!=trackedHi))
            throw new IllegalArgumentException("请按当前范围重新跟踪");
        double[][] local;
        if(mode==Motion.IMPACT){
            local=motion.impact(strength,lo,hi,centers);
        }else{
            local=motion.solve(mode,strength,lo,hi);
            if(centers!=null){
                boolean depthMode=(mode==4||mode==5)&&strength>0;
                double[][] fit=depthMode?lidPath(motion,lo,hi):null;
                double[][] xy=fit==null?motion.subjectPath(centers,lo,hi):new double[hi-lo][2];
                double[] roll=depthMode&&fit==null&&!lid?subjectRoll(motion,lo,hi):null;
                if(depthMode){
                    double[] z=fit==null?depth(motion,lo,hi):fit[3];
                    for(int i=0;i<z.length;i++){
                        if(fit!=null){
                            xy[i][0]=fit[0][i]-lidX;
                            xy[i][1]=fit[1][i]-lidY;
                            local[i][2]=-Motion.limit(fit[2][i]*strength*.01,.052);
                        }else if(roll!=null)local[i][2]=-Motion.limit(roll[i]*strength*.01,.036);
                        local[i][3]=Math.exp(-Motion.limit(z[i]*strength*.01,mode==5?.05:.032));
                    }
                }
                local=lock(local,strength,xy,motion.rate,fit!=null||roll!=null);
            }
        }
        int n=motion.path.size();
        if(local.length==n)return local;
        double[][] full=new double[n][];
        System.arraycopy(local,0,full,lo,local.length);
        Arrays.fill(full,0,lo,local[0]);
        Arrays.fill(full,hi,n,local[local.length-1]);
        return full;
    }
    // Each frame admits an interval of translations. Keep one composition
    // if possible. Otherwise change framing once, at the slowest feasible rate.
    private static void steer(double[][] a,int axis,double[] room,double rate){
        int n=a.length,first=0,last=0;
        double[] lower=new double[n],upper=new double[n],bias=new double[n];
        for(int i=0;i<n;i++){
            lower[i]=-room[i]-a[i][axis];upper[i]=room[i]-a[i][axis];
            if(lower[i]>lower[first])first=i;
            if(upper[i]<upper[last])last=i;
        }
        double left=lower[first],right=upper[last];
        if(left<=right){
            double offset=Math.max(left,Math.min(right,0));
            for(double[] pose:a)pose[axis]+=offset;
            return;
        }
        Motion.constrainBias(lower,upper,left-right);
        for(int i=0;i<n;i++){
            double mix=clip((i-first)/(double)(last-first),1);
            bias[i]=Math.max(lower[i],Math.min(upper[i],left+(right-left)*mix));
        }
        for(double width:new double[]{.55,.28,.12}){
            int r=Math.max(1,(int)Math.round(width*rate));
            double[] next=new double[n];
            for(int i=0;i<n;i++){
                double sum=0,weight=0;
                for(int j=Math.max(0,i-r);j<=Math.min(n-1,i+r);j++){
                    double v=r+1-Math.abs(i-j);sum+=v*bias[j];weight+=v;
                }
                next[i]=Math.max(lower[i],Math.min(upper[i],sum/weight));
            }
            bias=next;
        }
        for(int i=0;i<n;i++)a[i][axis]+=bias[i];
    }
    double[][] lock(double[][] data,int strength){
        return lock(data,strength,centers,30,false);
    }
    private double[][] lock(double[][] data,int strength,double[][] centers,double rate,boolean fitted){
        double rotation=fitted?1:lid?.32:.6;
        if(centers==null||strength==0)return data;
        double[] lo=new double[2],hi=new double[2],sorted=new double[centers.length];
        for(int a=0;a<2;a++){
            for(int i=0;i<centers.length;i++)sorted[i]=centers[i][a];
            Arrays.sort(sorted);
            int trim=sorted.length/60;
            lo[a]=sorted[trim];hi[a]=sorted[sorted.length-1-trim];
        }
        double gain=1-Math.pow(1-strength*.01,2);
        double travel=Math.max((hi[0]-lo[0])/w,(hi[1]-lo[1])/h);
        double x=(lo[0]+hi[0])*.5/w-.5,y=(lo[1]+hi[1])*.5/h-.5;
        double mean=0;for(double[] a:data)mean+=Math.log(a[3])/data.length;
        double ratio=Math.max((double)h/w,(double)w/h);
        double reserve=0,peakScale=1;
        for(double[] a:data){
            double span=1+Math.abs(a[2])*rotation*ratio;
            double scale=Math.exp(Motion.limit(Math.log(a[3])-mean,.048));
            reserve=Math.max(reserve,span/scale-1);
            peakScale=Math.max(peakScale,scale);
        }
        // Budget for the maximum output scale, including depth correction.
        double ceiling=lid?1.31:1.23;
        double crop=Math.min(ceiling/peakScale,1+travel*1.24*gain+reserve+Math.min(.006,travel*gain));
        // Allow a narrow edge transition on curved objects only.
        double extra=lid?.050:0;
        double[] room=new double[data.length];
        for(int i=0;i<data.length;i++){
            double[] a=data[i];double z=crop*Math.exp(Motion.limit(Math.log(a[3])-mean,.048));
            double r=Motion.limit(a[2]*rotation,Math.max(0,z-1)/ratio);
            double cs=Math.cos(r),sn=Math.sin(r);
            double u=centers[i][0]/w-.5,v=centers[i][1]/h-.5;
            a[0]=gain*z*(x-cs*u+sn*v*h/w);
            a[1]=gain*z*(y-cs*v-sn*u*w/h);
            // Scale about the observed lid while keeping the chosen ROI pivot.
            // Otherwise a zoom correction turns the vertical offset into bobbing.
            a[0]+=gain*(crop*lidX-z*(cs*lidX-sn*lidY))/w;
            a[1]+=gain*(crop*lidY-z*(sn*lidX+cs*lidY))/h;
            a[2]=r;a[3]=z;
            room[i]=Math.max(0,(z-1-Math.abs(r)*ratio)*.5/(1+ratio*Math.abs(r))-.002+extra);
        }
        for(int axis=0;axis<2;axis++)steer(data,axis,room,rate);
        // Suppress one-frame colour/scale glitches without losing the faster pan.
        // Use a symmetric filter so that corrections stay aligned with the footage.
        double[][] out=new double[data.length][4];
        for(int i=0;i<data.length;i++)for(int j=0;j<4;j++){
            int radius=j==2?2:1;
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
