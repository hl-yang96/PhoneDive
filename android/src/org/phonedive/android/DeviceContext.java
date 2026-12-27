package org.phonedive.android;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.location.Address;
import android.location.Geocoder;
import android.location.Location;
import android.location.LocationManager;
import android.os.CancellationSignal;
import android.os.SystemClock;
import java.time.ZonedDateTime;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

/** Foreground, opt-in city lookup. Model requests read a snapshot, never a location provider. */
final class DeviceContext {
    static final String COARSE=Manifest.permission.ACCESS_COARSE_LOCATION;
    private static final long MAX_AGE=30*60_000L;
    private static final ExecutorService resolver=Executors.newSingleThreadExecutor();
    private static volatile String city="";
    private static volatile long fixedAt;
    private static volatile CancellationSignal lookup;
    private static volatile String notice="未获取";
    private static SharedPreferences prefs(Context c){return c.getSharedPreferences("settings",0);}
    static boolean granted(Context c){return c.checkSelfPermission(COARSE)==PackageManager.PERMISSION_GRANTED;}
    static boolean automatic(Context c){return prefs(c).getBoolean("autoCity",false);}
    static String manual(Context c){return prefs(c).getString("manualCity","");}
    static String validCity(String text){
        if(text==null)return "";
        String v=text.trim();
        return v.matches("[\\p{L}\\p{M} ·.'-]{1,40}") ? v : "";
    }
    private static String current(Context c){
        if(!automatic(c))return manual(c);
        if(!granted(c) || SystemClock.elapsedRealtime()-fixedAt>=MAX_AGE)return "";
        return city;
    }
    static String description(Context c){
        String name=current(c);
        if(!automatic(c))return name.isEmpty()?"不提供位置":name+" · 手动设置";
        if(!granted(c))return "未授权 · 暂不提供城市";
        if(!name.isEmpty())return name+" · 大致位置";
        return fixedAt>0?"上次定位已过期":notice;
    }
    static void configure(Context c,boolean enabled,String name){
        cancel();
        city="";fixedAt=0;notice="未获取";
        prefs(c).edit().putBoolean("autoCity",enabled).putString("manualCity",enabled?"":name).apply();
    }
    static void cancel(){
        CancellationSignal signal=lookup;
        lookup=null;
        if(signal!=null)signal.cancel();
    }
    static void refresh(Activity a){
        if(!automatic(a) || !granted(a) || lookup!=null)return;
        if(fixedAt>0 && SystemClock.elapsedRealtime()-fixedAt<5*60_000L)return;
        Context app=a.getApplicationContext();
        CancellationSignal signal=new CancellationSignal();
        lookup=signal;
        notice="正在获取城市…";
        resolver.execute(()->{
            try{
                LocationManager lm=app.getSystemService(LocationManager.class);
                if(lm==null || !Geocoder.isPresent() || signal.isCanceled()) {finish(app,signal,"",0);return;}
                String provider=LocationManager.NETWORK_PROVIDER;
                if(!lm.isProviderEnabled(provider) && android.os.Build.VERSION.SDK_INT>=31)
                    provider=LocationManager.FUSED_PROVIDER;
                if(!lm.isProviderEnabled(provider)){finish(app,signal,"",0);return;}
                Location cached=lm.getLastKnownLocation(provider);
                if(cached!=null && age(cached)<5*60_000L){resolve(app,signal,cached);return;}
                lm.getCurrentLocation(provider,signal,resolver,loc->resolve(app,signal,loc));
            }catch(RuntimeException unavailable){finish(app,signal,"",0);}
        });
        a.getWindow().getDecorView().postDelayed(()->{
            if(lookup==signal){cancel();notice="暂时无法定位，可手动设置";}
        },12_000);
    }
    private static long age(Location loc){
        return SystemClock.elapsedRealtime()-loc.getElapsedRealtimeNanos()/1_000_000L;
    }
    private static void resolve(Context app,CancellationSignal signal,Location loc){
        String name="";
        try{
            if(!signal.isCanceled() && loc!=null && age(loc)>=0 && age(loc)<MAX_AGE){
                List<Address> results=new Geocoder(app,Locale.SIMPLIFIED_CHINESE)
                    .getFromLocation(loc.getLatitude(),loc.getLongitude(),1);
                if(results!=null && !results.isEmpty()){
                    Address result=results.get(0);
                    String admin=validCity(result.getAdminArea());
                    name=admin.endsWith("市")?admin:validCity(result.getLocality());
                    if(name.isEmpty())name=validCity(result.getSubAdminArea());
                }
            }
        }catch(Exception unavailable){name="";}
        finish(app,signal,name,loc==null?0:loc.getElapsedRealtimeNanos()/1_000_000L);
    }
    private static void finish(Context app,CancellationSignal signal,String name,long when){
        app.getMainExecutor().execute(()->{
            if(lookup!=signal || signal.isCanceled())return;
            lookup=null;
            if(!name.isEmpty() && granted(app) && automatic(app)){
                city=name;fixedAt=when;
            }else notice="暂时无法定位，可手动设置";
        });
    }
    static String snapshot(Context c) throws Exception {
        ZonedDateTime now=ZonedDateTime.now();
        return new JSONObject().put("now",now.toOffsetDateTime().withNano(0).toString())
            .put("zone",now.getZone().getId()).put("city",current(c))
            .put("automatic",automatic(c)).toString();
    }
}
