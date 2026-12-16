"""Offline illustration and content checks for trusted local renderers."""
import io
import math
import random
import wave


def sunset():
    """Procedural coastal landscape. No image model, downloads or text overlays."""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    rng = random.Random(733)
    w,h,y0,x0 = 1600,900,548,980
    stops = [(0,'23224c'),(182,'795185'),(335,'da6b80'),(470,'ff985d'),
             (547,'ffd593'),(548,'bb6876'),(640,'804d73'),(756,'392c52'),(899,'0d142a')]
    sky = Image.new('RGB',(1,h))
    for (a,lo),(b,hi) in zip(stops,stops[1:]):
        for y in range(a,b+1):
            sky.putpixel((0,y),tuple(round(x+(z-x)*(y-a)/(b-a)) for x,z in zip(bytes.fromhex(lo),bytes.fromhex(hi))))
    art = sky.resize((w,h))
    # A wide warm glow and finer layers of wispy backlit clouds.
    mask = Image.new('L',(w,h))
    mask.paste(ImageOps.invert(Image.radial_gradient('L')).resize((1200,850)),(x0-600,40))
    art.paste('#ffb33f',(0,0,w,h),mask.point(lambda v:v*v//310))
    cloud = Image.new('RGBA',art.size)
    pen = ImageDraw.Draw(cloud)
    for _ in range(54):
        x,y=rng.randrange(w),rng.randrange(90,470)
        for i in range(28):
            a=x+rng.randrange(-160,160)
            b=y+int(math.sin(a/80)*6)+rng.randrange(14)
            pen.ellipse((a,b,a+rng.randrange(40,166),b+rng.randrange(4,16)),(255,162,127,62))
            pen.ellipse((a,b-5,a+rng.randrange(40,166),b+6),(93,46,96,60))
    cloud=cloud.filter(ImageFilter.GaussianBlur(5))
    art.paste(cloud,mask=cloud)
    draw=ImageDraw.Draw(art)
    draw.ellipse((x0-83,380,x0+83,546),fill='#fff6b4')
    # Broken reflections widen towards the viewer.
    water=ImageDraw.Draw(art,'RGBA')
    for i in range(18500):
        y=rng.randrange(y0,h)
        t=(y-y0)/(h-y0)
        x=rng.randrange(w)
        size=int(rng.uniform(2,19)*(1+t*3))
        color=rng.choice([(250,148,123,58),(22,22,60,82),(240,156,166,38)])
        water.line((x,y,x+size,y),fill=color,width=1+int(t*2))
    for i in range(1750):
        t=rng.random()**2
        x=x0+rng.gauss(0,40+t*102)
        y=y0+t*(h-y0)
        water.line((x-4,y,x+rng.random()*(21+t*51),y),fill=(255,185+rng.randrange(70),110,int(210*(1-t)**2)),width=2)
    # Headlands with multi-scale ridge detail, kept clear of the solar disc.
    for side,length,base,rise,color in [(1,860,550,141,'#87435d'),(-1,490,551,99,'#8d455d'),
                                        (1,650,595,201,'#472952'),(-1,362,581,136,'#543154'),
                                        (1,405,683,215,'#18122d'),(-1,215,635,177,'#18122d')]:
        edge=0 if side==1 else w
        points=[(edge,base)]
        for x in range(length):
            ridge=sum(math.sin(x/f+length)*a for f,a in ((62,33),(21,10),(7,4),(2,2)))
            points.append((edge+side*x,base-(rise+ridge)*(1-x/length)**.79-rng.random()*3))
        draw.polygon(points,fill=color)
    for x,y,r in [(460,292,21),(538,265,12),(587,298,9),(403,317,11),(510,324,7)]:
        for d in (-1,1):
            draw.line([(x,y),(x+d*r*.45,y-r*.35),(x+d*r,y-r*.42)],fill='#361e42',width=max(2,r//5))
    return art


def check_frame(frame, illustration=False):
    from PIL import ImageStat
    thumb=frame.convert('RGB').resize((160,90))
    stats=ImageStat.Stat(thumb)
    if max(stats.stddev)<2 or (illustration and max(thumb.getcolors(14400))[0] > 14400*.94):
        raise ValueError('blank or low contrast frame')


def check_encoded(kind,data,expected):
    if kind=='wav':
        with wave.open(io.BytesIO(data)) as audio:
            samples=audio.readframes(audio.getnframes())
            if (audio.getnchannels(),audio.getsampwidth(),audio.getframerate())!=(1,2,16000):
                raise ValueError('wrong PCM format')
            if len(samples)!=expected*8000:
                raise ValueError('missing audio')
            import struct
            for i in range(expected):
                segment=struct.unpack_from('<4000h',samples,i*8000)
                if min(segment)>-100 or max(segment)<100 or max(map(abs,segment))>=32767:
                    raise ValueError('silent, offset or clipped tone')
    elif kind in ('gif','png'):
        from PIL import Image
        with Image.open(io.BytesIO(data)) as image:
            if image.format!=kind.upper() or image.n_frames!=expected:
                raise ValueError('missing frames')
            for i in range(expected):
                image.seek(i)
                check_frame(image)
    elif kind=='pdf':
        import re
        if not data.rstrip().endswith(b'%%EOF') or len(re.findall(rb'/Type\s*/Page\b',data))!=expected:
            raise ValueError('missing pages')
