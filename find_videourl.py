import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()
for kw in ['videoList', 'getThumbnail', 'getThumbnail2', '.mp4', 'videoUrl', 'auth_key', 'getVideoUrl', 'playUrl']:
    idx=0; cnt=0
    while cnt<4:
        i=text.find(kw, idx)
        if i<0: break
        print(f"\n--- {kw} @{i} ---")
        print(text[max(0,i-70):i+180].replace('\n',' '))
        idx=i+len(kw); cnt+=1
