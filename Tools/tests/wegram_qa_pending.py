"""Local check of the paired, Chinese-receiver / English-sender evidence. Never sends messages."""
import argparse, hashlib, json, re, sys
from pathlib import Path
from xml.etree import ElementTree as ET
from datetime import datetime, timezone

def require(value, message):
    if not value:
        raise ValueError(message)

def label(n):
    return n.get("text") or n.get("content-desc","")

def nodes(t):
    return list(t.iter("node"))

def bounds(n):
    return tuple(map(int, re.findall(r"\d+", n.get("bounds",""))))

def count(t):
    tabs = [n for n in nodes(t) if n.get("class")=="android.view.View" and label(n).startswith("待回复") and n.get("selected")=="true"]
    require(len(tabs)==1, "Select the pending tab")
    nums = re.findall(r"\d+", label(tabs[0]))
    require(len(nums)<=1,"Ambiguous counter")
    return int(nums[0]) if nums else 0

def check_counts(values, hits):
    a,b,c=values
    return b==a+1 and c==a and hits==[0,1,0]

def messages(t):
    return [label(n).splitlines() for n in nodes(t) if n.get("class")=="android.view.ViewGroup" and label(n)]

def is_delivered(t,token):
    return len([r for r in messages(t) if r[0]==token and any("Received at" in s for s in r[1:])])==1

def score(root, which):
    from PIL import Image, ImageChops, ImageDraw, ImageStat
    files={}
    def file(name):
        f=root/name
        files[name]=hashlib.sha256(f.read_bytes()).hexdigest()
        return f
    def tree(side,name):
        t=ET.parse(file(f"{side}-{name}.xml"))
        require(all(n.get("package")=="app.wegram.android.beta" and n.get("password")!="true" for n in nodes(t)), "Unverified package")
        return t
    # Use an avatar sample in the confirmed private thread as an independent
    # signal. Recycler rows expose geometry but no accessible peer text.
    mask=Image.new("L",(32,32))
    ImageDraw.Draw(mask).ellipse((2,2,29,29),fill=255)
    def sample(im,x,y,r):
        return im.crop((x-r,y-r,x+r,y+r)).resize((32,32)).convert("RGB")
    with Image.open(file("A-private-before.png")) as orig:
        require(orig.size==(1216,2640), "Uncalibrated device geometry")
        ref=sample(orig,243,207,60)
    def matching_rows(t,name):
        matches=[]
        with Image.open(file("A-"+name+".png")) as im:
            require(im.size==(1216,2640), "Changed screen geometry")
            for n in nodes(t):
                if n.get("class")!="android.view.ViewGroup":continue
                a,b,c,d=bounds(n)
                if a or c!=1216 or not 193<=d-b<=274:continue
                scores=[sum(ImageStat.Stat(ImageChops.difference(ref,sample(im,111,(d+b)//2,r)),mask).mean)/3 for r in (75,78)]
                if min(scores)<18:matches.append(b)
        return matches

    values, hits = [], []
    for phase in ["unread", "pending", "replied"]:
        name=which+"-"+phase
        t=tree("A",name)
        values.append(count(t))
        hits.append(len(matching_rows(t,name)))
    all_name=which+"-all"
    before=matching_rows(tree("A",all_name),all_name)
    require(len(before)==1, "No unique pre-read row")
    # Manually inspect the unread indicator on the identified all-chats row.
    incoming=messages(tree("A",which+"-read"))
    outgoing=messages(tree("B",which+"-outgoing"))
    marker="Wegram QA "+which+" reply"
    expected=("未接","Canceled Call") if which=="voice" else ("未接视频来电","Canceled Video Call")
    require(incoming[-1][0]==expected[0] and outgoing[-1][0]==expected[1], "Wrong call kind or another event intervened")
    require(any(s.startswith("已收到") for s in incoming[-1][1:]) and any("Not seen" in s for s in outgoing[-1][1:]), "Missing unread incoming event")
    require(any(m[0]=="Wegram QA baseline" for m in incoming) and any(m[0]=="Wegram QA baseline" for m in outgoing),"No paired marker")
    services=json.loads(file(which+"-service.json").read_text())
    require(any(v["B"]["active"] for v in services),"No outgoing call service")
    receipt=tree("B",which+"-receipt")
    require(any(m[0]==expected[1] and any(", Seen" in s for s in m[1:]) for m in messages(receipt)),"The sender has no read receipt")
    got_reply=is_delivered(receipt,marker)
    return {"status":"PASS" if check_counts(values,hits) and got_reply else "FAIL",
            "incoming":expected[0],"outgoing":expected[1],"counter":values,"visiblePeerMatches":hits,
            "replyReceivedByB":got_reply,"allChatsRowY":before[0],"evidenceSha256":files}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("evidence",type=Path)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    for path in (args.evidence,args.output):
        if path.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
            ap.error("Use a private folder outside the checkout.")
    report={"generatedUtc":datetime.now(timezone.utc).isoformat(),"case":"WG-05","source":"private A/B evidence replay"}
    for which in ("voice","video"):
        try:
            report[which]=score(args.evidence,which)
        except (OSError,ET.ParseError,ValueError,IndexError,KeyError,TypeError,ImportError) as exc:
            report[which]={"status":"BLOCKED","reason":type(exc).__name__}
        print(which,report[which]["status"])
    with args.output.open("x",encoding="utf8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    return 0 if all(report[k]["status"]=="PASS" for k in ("voice","video")) else 1

if __name__=="__main__":
    sys.exit(main())
