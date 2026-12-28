"""Encode local Pillow frames with bounded duration and no network inputs."""
import shutil, subprocess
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
        binary=shutil.which('ffmpeg')
        if not binary:
            import imageio_ffmpeg as ff
            binary=ff.get_ffmpeg_exe()
        args=[binary,'-v','error','-nostdin','-f','rawvideo','-pix_fmt','rgb24',
              '-s',f'{w}x{h}','-r',str(fps),'-i','pipe:0','-an','-c:v','libx264',
              '-pix_fmt','yuv420p','-threads','2','-movflags','+faststart',dst]
        with subprocess.Popen(args,stdin=subprocess.PIPE,env={'PATH':'/usr/bin:/bin'}) as proc:
            try:
                for i,img in enumerate(itertools.chain([first],frames)):
                    if i>=fps*60 or img.size!=(w,h):raise ValueError('Up to 60 seconds with fixed dimensions')
                    proc.stdin.write(img.convert('RGB').tobytes())
                proc.stdin.close()
                if proc.wait(timeout=25):raise RuntimeError('Encoding failed')
            finally:
                if proc.poll() is None:proc.kill()
        if not 100<os.stat(dst).st_size<=32000000:raise ValueError('Invalid video size')
        # Decode the generated file and count all frames, with no inherited credentials.
        decoded=subprocess.run([binary,'-nostdin','-v','error','-xerror','-threads','2','-i',dst,
            '-map','0:v:0','-vf','scale=16:9','-pix_fmt','gray','-f','rawvideo','pipe:1'],
            env={'PATH':'/usr/bin:/bin'},capture_output=True,timeout=25,check=True).stdout
        if len(decoded)!=(i+1)*144 or len(set(decoded))<2:raise ValueError('Video verification failed')
        os.link(dst,name)

