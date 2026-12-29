# kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
# Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
# If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
"""Read text in a picture with Windows' own OCR, and match it against known names."""
import ctypes as ct
import re
import threading
import time
import unicodedata
from collections import namedtuple
from contextlib import contextmanager
from uuid import UUID

import numpy as np
import cv2 as cv

Word = namedtuple('Word','text box')
Line = namedtuple('Line','text box words')
# For letters with a dark outline, in place of `colored`: how dark the outline is at most next to the brightest around it,
# and how tall a line is after the enlargement.
Outlined = namedtuple('Outlined','dark tall')

# Seconds before a read is given up.
TIMEOUT = 5
# The game's letters read best at about this enlargement; large pictures cost too much.
SCALE, LARGEST = 2, 2000*1700

_local = threading.local()


class _Rect(ct.Structure):
    _fields_ = [(n,ct.c_float) for n in 'xywh']


def _check(result):
    if result<0:
        raise RuntimeError(f"Windows OCR failed (0x{result&0xffffffff:08X}).")


def _call(obj, index, *args):
    """Call method number `index` of a COM object; args are ctypes values or (type, value)."""
    args = [a if isinstance(a,tuple) else (ct.c_void_p,a) for a in args]
    table = ct.cast(obj,ct.POINTER(ct.POINTER(ct.c_void_p)))[0]
    method = ct.WINFUNCTYPE(ct.c_int32,ct.c_void_p,*(t for t,_ in args))(table[index])
    _check(method(obj,*(v for _,v in args)))


def _get(obj, index, *args, kind=ct.c_void_p):
    """The value a method returns through its last argument."""
    out = kind()
    _call(obj,index,*args,(ct.c_void_p,ct.addressof(out)))
    return out.value if kind is not _Rect else out


@contextmanager
def _owned(*objects):
    try:
        yield objects[0] if len(objects)==1 else objects
    finally:
        for obj in objects:
            if obj:
                _release(obj)


def _release(obj):
    table = ct.cast(obj,ct.POINTER(ct.POINTER(ct.c_void_p)))[0]
    ct.WINFUNCTYPE(ct.c_uint32,ct.c_void_p)(table[2])(obj)


def _combase():
    dll = ct.WinDLL('combase')
    for name,args in (('RoInitialize',[ct.c_int]),
                      ('RoGetActivationFactory',[ct.c_void_p]*3),
                      ('WindowsCreateString',[ct.c_wchar_p,ct.c_uint32,ct.c_void_p]),
                      ('WindowsDeleteString',[ct.c_void_p])):
        getattr(dll,name).argtypes = args
        getattr(dll,name).restype = ct.c_int32
    dll.WindowsGetStringRawBuffer.argtypes = [ct.c_void_p,ct.c_void_p]
    dll.WindowsGetStringRawBuffer.restype = ct.c_void_p
    return dll


@contextmanager
def _string(dll, text):
    handle = ct.c_void_p()
    _check(dll.WindowsCreateString(text,len(text),ct.byref(handle)))
    try:
        yield handle
    finally:
        dll.WindowsDeleteString(handle)


def _text(dll, obj, index):
    handle = ct.c_void_p(_get(obj,index))
    try:
        length = ct.c_uint32()
        start = dll.WindowsGetStringRawBuffer(handle,ct.byref(length))
        return ct.wstring_at(start,length.value)
    finally:
        dll.WindowsDeleteString(handle)


def _factory(dll, name, iid):
    out = ct.c_void_p()
    guid = (ct.c_char*16).from_buffer_copy(UUID(iid).bytes_le)
    with _string(dll,name) as handle:
        _check(dll.RoGetActivationFactory(handle,guid,ct.byref(out)))
    return out.value


def _items(vector):
    """Each item of an IVectorView, released after use."""
    for i in range(_get(vector,7,kind=ct.c_uint32)):
        with _owned(_get(vector,6,(ct.c_uint32,i))) as item:
            yield item


def _engine(dll):
    """An English engine, else the user's own, else any that reads Latin letters."""
    with _owned(_factory(dll,'Windows.Media.Ocr.OcrEngine','5BFFA85A-3384-3540-9940-699120D428A8')) as statics, \
         _owned(_factory(dll,'Windows.Globalization.Language','9B0252AC-0C27-44F8-B792-9793FB66C63E')) as languages:
        limit = _get(statics,6,kind=ct.c_uint32)
        with _string(dll,'en-US') as tag, _owned(_get(languages,6,tag)) as english:
            engine = _get(statics,9,english)
        engine = engine or _get(statics,10)
        if engine:
            with _owned(_get(engine,7)) as language:
                if _latin(_text(dll,language,6)):
                    return engine,limit
            _release(engine)
        with _owned(_get(statics,7)) as found:
            for language in _items(found):
                if _latin(_text(dll,language,6)):
                    engine = _get(statics,9,language)
                    if engine:
                        return engine,limit
    raise RuntimeError("Windows has no OCR language installed. Add English under "
                       "Settings > Time & language > Language (with optical character recognition).")


def _latin(tag):
    return tag.split('-')[0] not in ('ar','be','bg','el','he','hi','ja','kk','ko','mk','ru','th','uk','zh') \
        and 'Cyrl' not in tag


def _ready():
    """This thread's (dll, engine, largest side, buffer factory, bitmap factory)."""
    state = getattr(_local,'state',None)
    if state is None:
        try:
            dll = _combase()
            result = dll.RoInitialize(1)
            # A thread already set up the other way can still use these classes.
            if result & 0xffffffff != 0x80010106:
                _check(result)
            # shortcut: these few objects live as long as the thread, fine while threads are few.
            engine,limit = _engine(dll)
            state = (dll,engine,limit,
                     _factory(dll,'Windows.Security.Cryptography.CryptographicBuffer',
                              '320B7E22-3CB0-4CDF-8663-1D28910065EB'),
                     _factory(dll,'Windows.Graphics.Imaging.SoftwareBitmap',
                              'DF0385DB-672F-4A9D-806E-C2442F343E86'))
        except (OSError,AttributeError) as error:
            raise RuntimeError(f"This Windows has no built-in OCR ({error}).") from error
        _local.state = state
    return state


def available():
    try:
        _ready()
        return True
    except RuntimeError:
        return False


def _wait(operation):
    iid = (ct.c_char*16).from_buffer_copy(UUID('00000036-0000-0000-C000-000000000046').bytes_le)
    with _owned(_get(operation,0,iid)) as info:
        end = time.monotonic()+TIMEOUT
        while (status := _get(info,7,kind=ct.c_int))==0:
            if time.monotonic()>end:
                _call(info,9)
                raise RuntimeError("Windows OCR did not answer in time.")
            time.sleep(.002)
        if status!=1:
            raise RuntimeError("Windows OCR failed to read the picture.")
        result = _get(operation,8)
        _call(info,10)
        return result


def cut_out(image, scale, outlined):
    """The enlarged letters in white on black. The outline cuts them off from the scenery, however bright that is."""
    unit = outlined.tall/21
    def around(size, kind=cv.MORPH_ELLIPSE):
        size = max(1,round(size*unit))*2+1
        return cv.getStructuringElement(kind,(size,size))
    gray = image if image.ndim==2 else image[:,:,:3].max(axis=2)
    gray = cv.resize(gray,None,fx=scale,fy=scale,interpolation=cv.INTER_CUBIC if scale>1 else cv.INTER_AREA)
    bright = cv.GaussianBlur(cv.dilate(gray,around(2)),(0,0),1.33*unit)
    _,parts,sizes,_ = cv.connectedComponentsWithStats(np.uint8(gray>outlined.dark*bright),connectivity=4)
    # Nothing in a name is as large as this. The first part is the outline itself.
    large = (sizes[:,3]>33*unit)|(sizes[:,2]>43*unit)
    large[0] = False
    scenery = cv.dilate(np.uint8(large[parts]),around(1.17))
    dark = cv.GaussianBlur(cv.erode(gray,around(2,cv.MORPH_RECT)),(0,0),1.33*unit)
    letters = np.where(scenery>0,np.minimum(dark,gray),gray)
    # Dark names become as white as the others.
    light = cv.GaussianBlur(cv.dilate(letters,around(2.67,cv.MORPH_RECT)),(0,0),1.6*unit).astype(np.float32)
    return np.uint8(np.clip((letters.astype(np.float32)-dark)/np.maximum(light-dark,14)*255,0,255))


def _prepare(image, scale, limit, colored):
    """The gray picture to read, with its enlargement and the added edge."""
    # Measured on the game's pictures: sharpened green reads white text best, and the
    # brightest channel reads the colored names on a line of their own.
    if isinstance(colored,Outlined):
        height,width = image.shape[:2]
        gray = cut_out(image,min(scale,(limit-40)/max(width,height)),colored)
        return (cv.copyMakeBorder(gray,20,20,20,20,cv.BORDER_CONSTANT),gray.shape[1]/width,gray.shape[0]/height,20)
    if image.ndim==2:
        gray = image
    elif colored:
        gray = image[:,:,:3].max(axis=2)
    else:
        gray = image[:,:,1]
        gray = cv.addWeighted(gray,2.5,cv.GaussianBlur(gray,(0,0),1.5),-1.5,0)
    height,width = gray.shape
    edge = 20
    if scale is None:
        scale = max(1,min(SCALE,(LARGEST/(width*height))**.5))
    scale = min(scale,(limit-2*edge)/max(width,height))
    if scale!=1:
        gray = cv.resize(gray,(max(1,round(width*scale)),max(1,round(height*scale))),
                         interpolation=cv.INTER_CUBIC if scale>1 else cv.INTER_AREA)
    # Letters touching the edge are missed, and tiny pictures are not read at all.
    gray = cv.copyMakeBorder(gray,edge,edge,edge,edge,cv.BORDER_REPLICATE)
    return np.ascontiguousarray(gray),(gray.shape[1]-2*edge)/width,(gray.shape[0]-2*edge)/height,edge


def _box(boxes):
    left,top,right,bottom = zip(*boxes)
    return min(left),min(top),max(right),max(bottom)


def read(image_bgr, scale=None, colored=False):
    """The lines of text in the picture, boxes in its own pixels. `colored` is for a
    tight crop of a line with colored words; it reads plain screens worse. Or see `Outlined`."""
    dll,engine,limit,buffers,bitmaps = _ready()
    if not image_bgr.size:
        return []
    gray,sx,sy,edge = _prepare(image_bgr,scale,limit,colored)
    height,width = gray.shape
    with _owned(_get(buffers,9,(ct.c_uint32,gray.size),(ct.c_void_p,gray.ctypes.data))) as buffer:
        # 62 is Gray8.
        bitmap = _get(bitmaps,9,buffer,(ct.c_int,62),(ct.c_int,width),(ct.c_int,height))
    with _owned(bitmap):
        with _owned(_get(engine,6,bitmap)) as operation:
            result = _wait(operation)
    lines = []
    with _owned(result), _owned(_get(result,6)) as found:
        for line in _items(found):
            words = []
            with _owned(_get(line,6)) as parts:
                for word in _items(parts):
                    r = _get(word,6,kind=_Rect)
                    box = (round((r.x-edge)/sx),round((r.y-edge)/sy),
                           round((r.x+r.w-edge)/sx),round((r.y+r.h-edge)/sy))
                    words.append(Word(_text(dll,word,7),box))
            lines.append(Line(_text(dll,line,7),_box([w.box for w in words]),words))
    return lines


def _plain(text):
    """Lower case with the letters OCR mixes up made equal."""
    # OCR puts accents on the game's letters; decomposing drops them with the rest.
    text = re.sub(r'[^a-z0-9|]','',unicodedata.normalize('NFKD',text).lower())
    return text.replace('rn','m').replace('vv','w').translate(str.maketrans('01i|5','ollls'))


def _distance(a, b):
    row = list(range(len(b)+1))
    for i,x in enumerate(a,1):
        last,row[0] = row[0],i
        for j,y in enumerate(b,1):
            last,row[j] = row[j],min(row[j]+1,row[j-1]+1,last+(x!=y))
    return row[-1]


def closest(text, names):
    """The known name standing in `text` as whole words, or None when unsure."""
    text = ''.join(c for c in unicodedata.normalize('NFKD',text) if not unicodedata.combining(c))
    words = [w for w in re.split(r'[^A-Za-z0-9|\'’-]+',text) if _plain(w)]
    known = [(name,_plain(name)) for name in dict.fromkeys(names)]
    best,found = None,set()
    for start in range(len(words)):
        joined = ''
        for end in range(start,len(words)):
            joined += words[end]
            window = _plain(joined)
            scores = [(_distance(window,plain),name,plain) for name,plain in known
                      if plain and abs(len(plain)-len(window))<=2]
            if scores:
                d = min(s[0] for s in scores)
                nearest = [s for s in scores if s[0]==d]
                # Two names equally near: unsure, unless one is spelled exactly so.
                if len(nearest)>1:
                    nearest = [s for s in nearest if s[1].lower().replace(' ','')==joined.lower()]
                # Short names must be exact: one letter makes another word. A name too
                # short to accept still counts above as a reason to be unsure.
                if len(nearest)==1 and d<=(0 if len(nearest[0][2])<6 else 1 if len(nearest[0][2])<12 else 2):
                    rank = (len(nearest[0][2]),-d,-start)
                    if best is None or rank>best:
                        best,found = rank,nearest[0][1]
            if len(window)>max((len(p) for _,p in known),default=0)+2:
                break
    return found if best else None
