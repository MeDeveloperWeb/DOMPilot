"""DOMPilot on real YouTube Short save-to-playlist states (captured read-only in Chrome, RESEARCH E25).
    .venv\Scripts\python tests\yt_save_flow_check.py [checkpoint]"""
import sys
sys.path.insert(0, "dompilot")
from extractor import Element
from runtime import Runtime

page = ["b:Guide","l:YouTube Home","b:Skip navigation","i:Search","b:Clear search query","b:Search","b:Search with your voice","b:Create","b:Notifications","b:Account menu","l:Home","l:Shorts","l:Subscriptions","l:You","b:Pause (k)","b:Mute (m)","b:Subtitles/CC turned on","b:More actions","b:Enter full screen (f)","b:Seek slider","b:Go to channel @AfterAditZZ","l:@AfterAditZZ","b:Subscribe","l:\"The Ending Is Wild\" - Space Force | Ray","l:#edit","b:Raya (Slowed) · Zericxxn","b:189k","b:1,019","b:Share","b:Remix","l:See more videos using this sound","b:Next video"]
menu = page + ["b:>> What the","b:Description","b:Save to playlist","b:Ambient mode","b:Captions English (auto-generated)","b:Full screen","b:Playback speed","b:Not interested","b:Don't recommend this channel","b:Report","b:Send feedback"]
dialog = page + ["b:Watch later Private","b:New playlist"]
form = page + ["b:Watch later Private","b:New playlist","i:Choose a title","i:Visibility Private","b:Collaborate","b:Cancel","b:Create"]
ROLE = {"b": "button", "l": "link", "i": "input"}

def els(items):
    return [Element(index=i, role=ROLE[s[0]], label=s[2:], selector="", href="x" if s[0] == "l" else "") for i, s in enumerate(items)]

from pathlib import Path
rt = Runtime(Path(sys.argv[1])) if len(sys.argv) > 1 else Runtime()
cases = [("page", page, "click More actions"), ("page", page, "save this video to the playlist Breakfast Week"),
         ("page", page, "click Save"),
         ("menu", menu, "click Save to playlist"), ("menu", menu, "click Save"),
         ("dialog", dialog, "click New playlist"), ("dialog", dialog, "click Breakfast Week"),
         ("dialog", dialog, "check Breakfast Week"), ("dialog", dialog, "create a new playlist"),
         ("form", form, "type Breakfast Week into Choose a title"), ("form", form, "type Breakfast Week into the playlist name field"),
         ("form", form, "click Create")]
for state, items, cmd in cases:
    E = els(items); rt.history = []
    r = rt.decide(None, cmd, E)
    e = r["element"]
    tops = "; ".join(f'{x.label[:18]} {p:.2f}' for x, p in r["ranking"][:3])
    print(f"{state:6} {cmd[:46]:46} -> {r['status']:5} {r['op']:6} [{e.index}] {e.role} \"{e.label[:24]}\" val={r['value']!r:16} conf {r['confidence']:.2f} logit {r['top_logit']:5.1f} | {tops}")
    if r["status"] != "act":
        print(f"{'':54}reason: {r['reason']}")
