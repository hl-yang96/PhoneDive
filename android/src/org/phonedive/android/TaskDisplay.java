package org.phonedive.android;

import android.app.ActivityOptions;
import android.app.ActivityManager;
import android.content.Intent;
import android.hardware.display.DisplayManager;
import android.view.Display;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import java.util.List;

/** Bind once to the requested secondary display. Never silently reconnect to another one. */
final class TaskDisplay {
    private final PhoneService service;
    private final Display display;
    final int id;
    TaskDisplay(PhoneService service, Display display) {
        this.service=service;
        this.display=display;
        id=display.getDisplayId();
        if(id<=0)throw new IllegalArgumentException("需要独立副屏");
    }
    static Display available(PhoneService service){
        Display chosen=null;
        for(Display d:service.getSystemService(DisplayManager.class).getDisplays()){
            if(d.getDisplayId()<=0 || !d.isValid() || d.getState()!=Display.STATE_ON)continue;
            if(!"scrcpy".equals(d.getName()) && !"PhoneDive Workspace".equals(d.getName()))continue;
            if(chosen!=null)throw new IllegalStateException("请只保留一块助手副屏");
            chosen=d;
        }
        if(chosen==null)throw new IllegalStateException("请先连接后台副屏，未操作主屏");
        return chosen;
    }
    void requireLive(){
        if(!display.isValid() || display.getState()!=Display.STATE_ON)
            throw new IllegalStateException("后台副屏已断开，任务暂停");
    }
    static AccessibilityNodeInfo primaryRoot(PhoneService service){
        AccessibilityWindowInfo w=topOn(service,0);
        return w==null?null:w.getRoot();
    }
    private AccessibilityWindowInfo top(){
        requireLive();
        return topOn(service,id);
    }
    private static AccessibilityWindowInfo topOn(PhoneService service,int id){
        List<AccessibilityWindowInfo> windows=service.getWindowsOnAllDisplays().get(id);
        AccessibilityWindowInfo best=null;
        if(windows!=null)for(AccessibilityWindowInfo w:windows){
            if(w.getDisplayId()!=id || w.getType()!=AccessibilityWindowInfo.TYPE_APPLICATION)continue;
            if(best==null || w.getLayer()>best.getLayer())best=w;
        }
        return best;
    }
    AccessibilityNodeInfo root(){
        AccessibilityWindowInfo w=top();
        return w==null?null:w.getRoot();
    }
    String identity(){
        AccessibilityWindowInfo w=top();
        if(w==null)return "workspace/display:"+id+":empty";
        AccessibilityNodeInfo n=w.getRoot();
        try{return (n==null?"workspace":n.getPackageName())+"/display:"+id+":"+w.getId();}
        finally{if(n!=null)n.recycle();}
    }
    boolean back(){
        AccessibilityNodeInfo node=root();
        if(node==null)return false;
        try {
            // Only use a labelled in-app back button. GLOBAL_ACTION_BACK can affect display 0.
            for(String label:new String[]{"返回","Navigate up","Back"}){
                for(AccessibilityNodeInfo n:node.findAccessibilityNodeInfosByText(label)){
                    if(n.isVisibleToUser() && n.isClickable() && (label.contentEquals(String.valueOf(n.getContentDescription())) || label.contentEquals(String.valueOf(n.getText()))))
                        return n.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                }
            }
            return false;
        }finally{node.recycle();}
    }
    void launch(Intent intent){
        requireLive();
        AccessibilityNodeInfo primary=primaryRoot(service);
        if(primary!=null){
            try{
                if(intent.getComponent()!=null && intent.getComponent().getPackageName().contentEquals(String.valueOf(primary.getPackageName())))
                    throw new IllegalStateException("主屏正在使用这个应用，请先切换到其他应用");
            }finally{primary.recycle();}
        }
        if(!service.getSystemService(ActivityManager.class).isActivityStartAllowedOnDisplay(service,id,intent))
            throw new IllegalStateException("当前应用不支持副屏，请改用前台任务");
        ActivityOptions options=ActivityOptions.makeBasic().setLaunchDisplayId(id);
        service.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_MULTIPLE_TASK),options.toBundle());
    }
}
