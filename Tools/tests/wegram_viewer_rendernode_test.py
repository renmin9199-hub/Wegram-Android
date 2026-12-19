#!/usr/bin/env python3
"""Test PhotoViewer blur node reuse and detach with host recording doubles."""
from pathlib import Path
import argparse
import subprocess
import tempfile
from wegram_photo_viewer_release_test import UI, block

TEST = r"""
import java.util.*;
class ViewerNodes {
  static class RenderEffect {
    static RenderEffect createColorFilterEffect(Object filter){return new RenderEffect();}
    static RenderEffect createBlurEffect(float x,float y,Object mode){return new RenderEffect();}
  }
  static class ColorMatrix {
    final int key;
    ColorMatrix(int x){key=x;}
  }
  static class ColorMatrixColorFilter { ColorMatrixColorFilter(ColorMatrix m){} }
  static class Hash {
    int k;
    void start(){k=0;}
    void add(ColorMatrix m){k=m.key*2;}
    void add(boolean x){if(x)k++;}
    long get(){return k;}
  }
  static class LongSparseArray<T> extends LinkedHashMap<Long,T>{
    T valueAt(int i){return new ArrayList<>(values()).get(i);}
    void removeAt(int i){remove(new ArrayList<>(keySet()).get(i));}
  }
  static class Shader {enum TileMode {CLAMP}}
  static float dp(float n){return 3*n;}
  static class DownscaleScrollableNoiseSuppressor {
    static float downscaleRadius(float x,float factor){return x/factor;}
  }
  static class Canvas {
    void save(){}
    void scale(float x,float y){}
    void drawRenderNode(RenderNode n){}
    void restore(){}
  }
  static class RenderNode {
    boolean live;
    int w,h,count;
    RenderNode(String n){}
    void setRenderEffect(RenderEffect e){}
    boolean setPosition(int l,int t,int r,int b){boolean c=r!=w||b!=h;w=r;h=b;return c;}
    int getWidth(){return w;}
    int getHeight(){return h;}
    boolean hasDisplayList(){return live;}
    Canvas beginRecording(){count++;return new Canvas();}
    void endRecording(){live=true;}
    void discardDisplayList(){live=false;}
  }
  RenderNode renderNode,renderNodeBlurred,renderNodeGlassed;
  Hash renderNodeHashBuilder=new Hash();
  LongSparseArray<RenderNode> matrixRenderNodes=new LongSparseArray<>();
  /*METHODS*/
  int runs;
  void check(boolean v){if(!v)throw new AssertionError("node check "+(runs+1));runs++;}
  void test(){
    ColorMatrix m=new ColorMatrix(4);
    check(getRenderNodeColorMatrix(m,false)==null);
    RenderNode base=renderNode=new RenderNode("base");
    base.setPosition(0,0,1200,2400);base.endRecording();
    RenderNode a=getRenderNodeColorMatrix(m,false);
    check(a==getRenderNodeColorMatrix(new ColorMatrix(4),false)&&a.count==1);
    RenderNode b=getRenderNodeColorMatrix(m,true);
    check(a!=b && a.w==200 && b.w==400);
    base.setPosition(0,0,1800,2400);
    check(a==getRenderNodeColorMatrix(m,false) && a.count==2 && a.w==300);
    a.discardDisplayList();
    check(a==getRenderNodeColorMatrix(m,false)&&a.count==3);
    RenderNode blurred=renderNodeBlurred,glass=renderNodeGlassed;
    for(int i=0;i<200;i++)getRenderNodeColorMatrix(new ColorMatrix(i),i%2==1);
    check(matrixRenderNodes.size()==4);
    List<RenderNode> old=new ArrayList<>(matrixRenderNodes.values());
    releaseViewerRenderNodes();
    check(matrixRenderNodes.size()==0&&renderNode==null&&renderNodeBlurred==null&&renderNodeGlassed==null);
    check(!base.live&&!blurred.live&&!glass.live);
    check(old.stream().noneMatch(n->n.live));
    releaseViewerRenderNodes();
    renderNode=new RenderNode("new");
    renderNode.setPosition(0,0,600,1200);
    RenderNode reopened=getRenderNodeColorMatrix(m,true);
    check(reopened!=b&&reopened.w==200&&reopened.live);
    System.out.println("PASS "+runs+" host checks: matrix reuse, bounds, detach, reopen");
  }
  public static void main(String[] args){new ViewerNodes().test();}
}
"""


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--java", default="java")
    cli.add_argument("--javac", default="javac")
    args = cli.parse_args()
    source = (UI / "PhotoViewer.java").read_text(encoding="utf-8")
    assert "this == PhotoViewer.this.containerView) {\n                releaseViewerRenderNodes();" in source
    methods = "\n".join(block(source, key) for key in (
        "private RenderNode getRenderNodeBlurred(", "private RenderNode getRenderNodeColorMatrix(",
        "private void releaseViewerRenderNodes("))
    with tempfile.TemporaryDirectory(prefix="wegram-viewer-nodes-") as tmp:
        path = Path(tmp) / "ViewerNodes.java"
        path.write_text(TEST.replace("/*METHODS*/", methods), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(path)], timeout=90, check=True)
        subprocess.run([args.java, "-cp", tmp, "ViewerNodes"], timeout=45, check=True)


if __name__ == "__main__":
    main()
