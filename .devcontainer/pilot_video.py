"""Encode local Pillow frames with bounded duration and no network inputs."""
import imageio_ffmpeg as ff
import pathlib, re, os, tempfile
def save(name, frames, fps=15):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.mp4',name) or not isinstance(fps,int) or not 1<=fps<=30:
        raise ValueError('Use a simple .mp4 name and 1-30 fps')
    frames=iter(frames)
    first=next(frames)
    w,h=first.size
    if w%2 or h%2 or not (2<=w<=1280 and 2<=h<=1280):raise ValueError('Use even dimensions up to 1280')
    import itertools
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        dst=str(pathlib.Path(tmp)/'out.mp4')
        writer=ff.write_frames(dst,(w,h),fps=fps,codec='libx264',macro_block_size=1,output_params=['-threads','2','-movflags','+faststart'])
        writer.send(None)
        try:
            for i,img in enumerate(itertools.chain([first],frames)):
                if i>=fps*60 or img.size!=(w,h):raise ValueError('Up to 60 seconds with fixed dimensions')
                writer.send(img.convert('RGB').tobytes())
        finally:writer.close()
        if not 100<os.stat(dst).st_size<=32000000:raise ValueError('Invalid video size')
        os.link(dst,name)
