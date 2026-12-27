package studio.aipoint.mobile;

import java.util.Arrays;

/** Fit an ellipse to a connected component on the small analysis proxy.
 * Only the extreme pixels of each column can be on its convex hull. */
final class Lid {
    private final int w;
    private final int[] top,bottom,hull;
    private final double[][] eq=new double[5][6];
    private final double[] row=new double[6];

    Lid(int width){
        w=width;
        top=new int[w];bottom=new int[w];hull=new int[2*w+2];
    }

    private int push(int n,int min,int pt){
        while(n>=min+2){
            int a=hull[n-2],b=hull[n-1];
            if((b%w-a%w)*(pt/w-a/w)>(b/w-a/w)*(pt%w-a%w))break;
            n--;
        }
        hull[n++]=pt;
        return n;
    }

    // Centring and uniform scaling keep the five normal equations small.
    // Solve A*x² + 2*B*x*y + C*y² + D*x + E*y = 1 with partial pivoting.
    private boolean solve(){
        for(int i=0;i<5;i++){
            int k=i;
            for(int j=i+1;j<5;j++)if(Math.abs(eq[j][i])>Math.abs(eq[k][i]))k=j;
            if(Math.abs(eq[k][i])<1e-7)return false;
            double[] swap=eq[i];eq[i]=eq[k];eq[k]=swap;
            double divisor=eq[i][i];
            for(int j=i;j<6;j++)eq[i][j]/=divisor;
            for(int j=0;j<5;j++)if(j!=i){
                double scale=eq[j][i];
                for(int col=i;col<6;col++)eq[j][col]-=scale*eq[i][col];
            }
        }
        return true;
    }

    // Append the fitted centre, orientation and log diameter to a colour hit.
    // On a clipped, rectangular or ambiguous contour keep the ordinary hit.
    double[] fit(double[] hit,int[] pixels,int count,int l,int r,int t,int b){
        if(r-l<22||b-t<7||r-l<1.2*(b-t))return hit;
        Arrays.fill(top,l,r+1,Integer.MAX_VALUE);
        Arrays.fill(bottom,l,r+1,-1);
        for(int i=0;i<count;i++){
            int p=pixels[i],x=p%w;
            top[x]=Math.min(p,top[x]);bottom[x]=Math.max(p,bottom[x]);
        }
        int n=0;
        for(int x=l;x<=r;x++)if(bottom[x]>=0)n=push(n,0,top[x]);
        int turn=n-1;
        for(int x=r;x>=l;x--)if(bottom[x]>=0)n=push(n,turn,bottom[x]);
        n=push(n,turn,top[l])-1;
        if(n<9)return hit;
        double x0=(l+r)*.5,y0=(t+b)*.5,s=(r-l)*.5;
        for(double[] a:eq)Arrays.fill(a,0);
        for(int k=0;k<n;k++){
            double x=(hull[k]%w-x0)/s,y=(hull[k]/w-y0)/s;
            row[0]=x*x;row[1]=2*x*y;row[2]=y*y;row[3]=x;row[4]=y;row[5]=1;
            for(int i=0;i<5;i++)for(int j=0;j<6;j++)eq[i][j]+=row[i]*row[j];
        }
        if(!solve())return hit;
        double a=eq[0][5],d=eq[1][5],c=eq[2][5],e=eq[3][5],f=eq[4][5];
        double det=a*c-d*d;
        if(!(a>0&&det>1e-7))return hit;
        double cx=(d*f-c*e)/(2*det),cy=(d*e-a*f)/(2*det);
        double h=1-(cx*e+cy*f)*.5,gap=Math.hypot(a-c,2*d);
        double major=2*s*Math.sqrt(2*h/(a+c-gap)),minor=2*s*Math.sqrt(2*h/(a+c+gap));
        double angle=.5*Math.atan2(-2*d,c-a);
        if(!(minor>.16*major&&minor<.78*major&&major>1.8*s&&major<2.76*s
            &&Math.abs(angle)<1&&count>.32*major*minor))return hit;
        int bad=0;
        for(int k=0;k<n;k++){
            double x=(hull[k]%w-x0)/s-cx,y=(hull[k]/w-y0)/s-cy;
            double err=Math.abs(Math.sqrt((a*x*x+2*d*x*y+c*y*y)/h)-1);
            if(err>.18||err>.09&&++bad>n*.16)return hit;
        }
        return new double[]{hit[0],hit[1],hit[2],hit[3],hit[4],
            x0+cx*s+.5,y0+cy*s+.5,angle,Math.log(major)};
    }
    // Only bridge brief gaps. A change of landmark or a long occlusion must
    // fall back to the ordinary tracker for the entire selected range.
    static double[][] path(double[][] hits,int anchor,double rate){
        if(hits==null||anchor<0||anchor>=hits.length||hits[anchor]==null)return null;
        int n=hits.length,count=0,prev=-1;
        double[][] out=new double[4][n];
        double[] sample=new double[9];
        for(int i=0;i<n;i++){
            double[] a=hits[i];
            if(a==null)continue;
            // A glint can merge with the rim for one or two proxy frames.
            // Treat a short excursion in diameter as a missing observation.
            int size=0;
            for(int j=Math.max(0,i-4);j<=Math.min(n-1,i+4);j++)
                if(hits[j]!=null)sample[size++]=hits[j][8];
            Arrays.sort(sample,0,size);
            if(size>=5&&Math.abs(a[8]-sample[size/2])>.065){
                if(i==anchor)return null;
                continue;
            }
            if(i-prev-1>Math.max(2,.15*rate))return null;
            if(prev>=0&&(Math.abs(a[7]-hits[prev][7])>.12*(i-prev)||
                    Math.abs(a[8]-hits[prev][8])>.11*(i-prev)))return null;
            for(int j=0;j<4;j++){
                double next=a[j+5],last=prev>=0?out[j][prev]:next;
                for(int k=prev+1;k<=i;k++)out[j][k]=last+(next-last)*(k-prev)/(i-prev);
            }
            prev=i;count++;
        }
        if(count<Math.max(5,.8*n)||n-prev-1>Math.max(2,.15*rate))return null;
        for(double[] axis:out)Arrays.fill(axis,prev+1,n,axis[prev]);
        return out;
    }
}
