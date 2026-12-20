package studio.aipoint.mobile;

import java.util.Arrays;

final class Timeline {
    double start,end,hero;
    double[] speeds={1,1,1,1,1}, times;
    Timeline(double seconds){end=seconds;hero=end/2;build();}
    void build(){
        if(!Double.isFinite(end-start)||end-start<.19)throw new IllegalArgumentException("片段太短");
        hero=Math.max(start,Math.min(end,hero));
        int count=Math.max(120,(int)Math.ceil((end-start)*240));
        times=new double[count+1];
        double step=(end-start)/count;
        for(int i=0;i<count;i++)times[i+1]=times[i]+step/speed(start+step*(i+.5));
    }
    double speed(double sourceSecond){
        double u=Math.min(4,Math.max(0,(sourceSecond-start)/(end-start)*4));
        int i=Math.min(3,(int)u);
        double f=u-i;
        return speeds[i]+(speeds[i+1]-speeds[i])*f*f*(3-2*f);
    }
    double length(){return times[times.length-1];}
    double output(double sourceSecond){
        double u=Math.min(1,Math.max(0,(sourceSecond-start)/(end-start)))*(times.length-1);
        int i=Math.min((int)u,times.length-2);
        return times[i]+(times[i+1]-times[i])*(u-i);
    }
    double source(double sec){
        if(sec<=0)return start;
        if(sec>=length())return end;
        int i=Arrays.binarySearch(times,sec);
        if(i<0)i=-i-2;
        double f=(sec-times[i])/(times[i+1]-times[i]);
        return start+(end-start)*(i+f)/(times.length-1);
    }
    int count(){return Math.max(1,(int)Math.round(60*length()));}
    Timeline copy(){
        Timeline t=new Timeline(end);
        t.start=start;t.hero=hero;t.speeds=speeds.clone();t.build();return t;
    }
}
