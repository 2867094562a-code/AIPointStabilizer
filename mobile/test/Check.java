package studio.aipoint.mobile;

// Run in a separate test VM via app_process. Only the test code uses the mock transport.
import java.io.*;
import java.net.*;
import javax.net.ssl.HttpsURLConnection;
import java.security.cert.Certificate;
import org.json.*;

public final class Check {
    private static void require(boolean v){if(!v)throw new AssertionError();}
    static final class Fixture extends HttpsURLConnection {
        ByteArrayOutputStream request=new ByteArrayOutputStream();
        Fixture(URL url){super(url);}
        public void connect(){}
        public void disconnect(){}
        public boolean usingProxy(){return false;}
        public String getCipherSuite(){return "";}
        public Certificate[] getLocalCertificates(){return null;}
        public Certificate[] getServerCertificates(){return null;}
        public OutputStream getOutputStream(){return request;}
        public int getResponseCode(){
            boolean isMimo=url.getHost().equals("api.xiaomimimo.com");
            require("POST".equals(getRequestMethod()));
            require(!getInstanceFollowRedirects());
            require(url.getPath().equals("/v1/chat/completions"));
            require(isMimo?"test-only".equals(getRequestProperty("api-key")):"Bearer test-only".equals(getRequestProperty("Authorization")));
            require(request.toString().contains("samples=2"));
            if(url.getHost().equals("api.openai.com")){
                try{
                    JSONObject body=new JSONObject(request.toString());
                    require(body.has("max_completion_tokens")&&!body.getBoolean("store"));
                    require("json_object".equals(body.getJSONObject("response_format").getString("type")));
                    JSONArray parts=body.getJSONArray("messages").getJSONObject(0).getJSONArray("content");
                    require(parts.length()==3);
                    require(parts.getJSONObject(0).getString("text").contains("主体推荐"));
                    require(!request.toString().contains("42.12345"));
                    JSONObject image=parts.getJSONObject(2).getJSONObject("image_url");
                    require("low".equals(image.getString("detail")));
                    require(image.getString("url").startsWith("data:image/jpeg;base64,"));
                }catch(JSONException e){throw new AssertionError(e);}
            }else require(!request.toString().contains("image_url"));
            require(!request.toString().contains("test-only"));
            return 200;
        }
        public InputStream getInputStream(){
            try{
                JSONObject data=new JSONObject().put("mode","步行强稳").put("strength",91).put("reason","模拟测试").put("start",0).put("end",.9).put("hero",.45).put("speeds",new JSONArray("[1,1,0.6,1,1]"));
                JSONObject answer=new JSONObject().put("message",new JSONObject().put("content",data.toString()));
                return new ByteArrayInputStream(new JSONObject().put("choices",new JSONArray().put(answer)).toString().getBytes("UTF-8"));
            }catch(Exception e){throw new AssertionError(e);}
        }
    }
    public static void main(String[] args)throws Exception{
        URL.setURLStreamHandlerFactory(protocol->"https".equals(protocol)?new URLStreamHandler(){
            protected URLConnection openConnection(URL u){return new Fixture(u);}
        }:null);
        Motion m=new Motion(144,256);int[] pixels=new int[144*256];java.util.Random r=new java.util.Random(4);
        for(int i=0;i<pixels.length;i++)pixels[i]=r.nextInt(256);
        int[] shifted=new int[pixels.length];System.arraycopy(pixels,0,shifted,4,pixels.length-4);
        m.add(pixels);m.add(shifted);require(Math.abs(m.path.get(1)[0]-4)<.3);
        Product prod=new Product(144,256);
        for(int i=0;i<5;i++){
            java.util.ArrayList<double[]> flow=new java.util.ArrayList<>();
            for(int j=-2;j<3;j++)flow.add(new double[]{j,0,2,1});
            prod.add(new int[144*256],flow);
        }
        prod.track(new double[]{.25,.25,.5,.5},false,2);
        require(prod.centers[0][0]==68&&prod.centers[2][0]==72&&prod.centers[4][0]==76);
        require(prod.centers[0][1]==126&&prod.centers[4][1]==130);
        // Excluded motion must not affect zoom, lock or the first kept pose.
        Motion cut=new Motion(144,256);
        cut.stamps=new double[]{0,.12,.28,.43,.75};
        for(double x:new double[]{-90,25,25,25,190})
            cut.path.add(new double[]{x,x,0,0,x,x,0,0});
        require(java.util.Arrays.equals(cut.range(.12,.75,1000),new int[]{1,4}));
        for(int id=0;id<Motion.MODES.length;id++)for(double[] row:cut.solve(id,95,1,4))
            require(java.util.Arrays.equals(row,new double[]{0,0,0,1}));
        prod.track(new double[]{.25,.25,.5,.5},false,2,1,4);
        require(prod.centers[1][0]==70&&prod.centers[3][0]==74);
        double[][] bounded=prod.solve(cut,4,95,1,4);
        require(bounded.length==5&&bounded[1][3]<1.1);
        try{prod.track(prod.roi,false,0,1,4);require(false);}
        catch(IllegalArgumentException expected){require(prod.reference==2);}
        Product packageTrack=new Product(100,150);
        for(int i=0;i<20;i++){
            int[] rgb=new int[15000];
            if(i<9||i>11)for(int y=38;y<99;y++)
                for(int x=22+i;x<55+i;x++)rgb[y*100+x]=0xffca2691;
            packageTrack.add(rgb,new java.util.ArrayList<>());
        }
        require(!Subjects.find(packageTrack,0).isEmpty());
        packageTrack.track(new double[]{.21,.2,.44,.51},false,5);
        require(Math.abs(packageTrack.centers[5][0]-43)<.01);
        require(packageTrack.centers[10][4]<.35&&packageTrack.centers[19][4]>.35);
        require(Math.abs(packageTrack.centers[19][0]-57)<2);
        double[][] savedPath=packageTrack.centers;
        try{packageTrack.track(new double[]{0,0,.01,.02},false);require(false);}
        catch(IllegalArgumentException expected){require(packageTrack.centers==savedPath);}
        for(int i=0;i<Motion.MODES.length;i++){
            double[][] stable=m.solve(i,100);
            require(stable[1][0]<=0&&stable[1][3]>=1&&stable[1][3]<=1.22);
            double[] neutral=m.solve(i,0)[0];require(neutral[0]==0&&neutral[3]==1);
        }
        long[] pts={4000,21000,61000,77500,1200000};
        Timeline window=new Timeline(.3);
        window.start=.015;window.end=.25;window.build();
        require(FrameTimes.inCut(pts,window,.015,1250)==1);
        require(FrameTimes.inCut(pts,window,.25,1250)==3);
        long[] regular={0,50000,100000,150000,200000,250000,300000};
        require(FrameTimes.inCut(regular,window,.249,350)==4);
        require(FrameTimes.inCut(regular,window,.05,350)==1);
        require(FrameTimes.position(pts,0)==0);
        require(FrameTimes.position(pts,.041)==1.5);
        require(FrameTimes.position(pts,.11)==3);
        require(FrameTimes.position(pts,2)==4);
        require(Math.abs(FrameTimes.videoTime(pts,1.26-1./60,1260)-1.2)<.00001);
        require(FrameTimes.videoTime(pts,2,2000)==2);
        // Millisecond metadata rounding and the natural last 24/30 Hz frame
        // must not trigger tail easing. Still interpolate real slow motion.
        for(int fps:new int[]{24,30,60}){
            int count=478;
            long[] nativePts=new long[count];
            for(int k=0;k<count;k++)nativePts[k]=k*1000000L/fps;
            int duration=(int)Math.ceil(count*1000./fps);
            Timeline normal=new Timeline(duration*.001);
            for(int k=0;k<count;k++){
                double s=k/(double)fps;
                double pos=FrameTimes.inCut(nativePts,normal,s,duration);
                require(FrameTimes.exportPosition(pos,true)==k);
                require(FrameTimes.videoTime(nativePts,s,duration)==s);
            }
            normal.speeds=new double[]{.5,.5,.5,.5,.5};
            normal.build();
            double between=FrameTimes.inCut(nativePts,normal,normal.source(1./fps),duration);
            require(Math.abs(FrameTimes.exportPosition(between,true)-.5)<.0001);
        }
        require(FrameTimes.exportPosition(3.015,true)==3);
        require(FrameTimes.exportPosition(3.985,true)==4);
        require(FrameTimes.exportPosition(3.45,true)==3.45);
        require(FrameTimes.exportPosition(3.45,false)==3);
        require(FrameTimes.exportPosition(3.5,false)==4);
        m.stamps=new double[]{.1,.8};
        require(Math.abs(m.sample(new double[][]{{0},{1}},.45)[0]-.5)<1e-7);
        Timeline t=new Timeline(5.461);
        t.hero=2.73;t.speeds=new double[]{1,.8,.5,.8,1};t.build();
        require(t.count()==442);
        for(int i=0;i<100;i++){
            double time=t.end*i/100;
            require(Math.abs(t.source(t.output(time))-time)<1e-7);
        }
        Music groove=Music.groove();
        require(groove.align(t)==3.5);
        require(Math.abs(t.output(t.hero)+groove.offset-3.5)<1e-7);
        require(groove.render(t).length==t.count()*735);
        Music.Track encoded=groove.encode(t);
        require(encoded.packets.size()==(t.count()*735+1023)/1024);
        if(args.length==1){
            android.media.MediaMuxer mux=new android.media.MediaMuxer(args[0],0);
            try{
                int track=mux.addTrack(encoded.format);
                mux.start();encoded.mux(mux,track,t.count());mux.stop();
            }finally{mux.release();}
        }
        for(String base:new String[]{Advisor.MIMO,"https://example.invalid/v1"}){
            Advisor result=Advisor.ask(base,"mock","test-only",m,null,900);
            require(result.mode==1&&result.strength==91);
        }
        Motion cropped=new Motion(144,256);
        for(double x:new double[]{-99,10,10,140})cropped.path.add(new double[]{x,x,0,0,x,x,0,0});
        cropped.setTimes(new double[]{0,.25,.5,.75},2000);
        int[] sent=new int[4];
        Product selected=new Product(144,256);
        selected.centers=new double[][]{null,{42.12345,72,1,1,1},{43,72,1,1,1},null};
        selected.quality=1;selected.trackedLo=1;selected.trackedHi=3;selected.reference=2;
        Advisor plan=Advisor.ask("https://api.openai.com/v1","mock","test-only",cropped,i->{
            sent[i]++;
            return android.graphics.Bitmap.createBitmap(100,160,android.graphics.Bitmap.Config.ARGB_8888);
        },2000,.5,1.5,selected);
        require(java.util.Arrays.equals(sent,new int[]{0,1,1,0}));
        require(plan.start==.5&&Math.abs(plan.end-1.4)<1e-7&&Math.abs(plan.hero-.95)<1e-7);
        require(plan.reference==2&&plan.speeds[2]<=.85);
        require(cropped.stats(1,3).contains("dx/width=0.0"));
        try{Advisor.parse(new JSONObject().put("mode","手持轻稳").put("strength",130).toString());throw new AssertionError();}
        catch(IOException expected){}
        try{Advisor.ask("http://example.invalid/v1","mock","test-only",m,null,900);throw new AssertionError();}
        catch(IOException expected){}
        System.out.println("PASS: local motion; seven modes; retiming; music sync; MiMo and compatible mock; invalid range and URL");
    }
}
