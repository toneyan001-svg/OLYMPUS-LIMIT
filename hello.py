# SPDX-License-Identifier: MPL-2.0
"""Windows Hello for desktop windows via UserConsentVerifierInterop.h."""
import ctypes as ct
from uuid import UUID
import time
from vault import Problem

P=ct.c_void_p
I=ct.c_int32
BYREF=ct.byref
INTEROP='39e050c3-4e74-441a-8dc0-b81104df949c'
OPERATION='fd596ffd-2318-558f-9dbe-d21df43764a5'
INFO='00000036-0000-0000-c000-000000000046'


def iid(value):
    return (ct.c_ubyte*16).from_buffer_copy(UUID(value).bytes_le)


def call(obj,slot,*args):
    table=ct.cast(obj,ct.POINTER(ct.POINTER(P)))[0]
    method=ct.WINFUNCTYPE(I,P,*([P]*len(args)))(table[slot])
    result=method(obj,*args)
    if result<0:
        raise OSError(result)


def request(hwnd,*,probe=False):
    """Run on a dedicated worker while the UI thread continues processing messages."""
    api=ct.OleDLL('combase')
    api.RoInitialize(1)
    objects=[]
    strings=[]
    def hstring(text):
        s=P()
        api.WindowsCreateString(ct.c_wchar_p(text),len(text),BYREF(s))
        strings.append(s)
        return s
    try:
        factory,op,info=P(),P(),P()
        api.RoGetActivationFactory(hstring('Windows.Security.Credentials.UI.UserConsentVerifier'),iid(INTEROP),BYREF(factory))
        objects.append(factory)
        if probe:
            return bool(factory.value)
        call(factory,6,hwnd,hstring('OLYMPUS LIMIT'),iid(OPERATION),BYREF(op))
        objects.append(op)
        call(op,0,iid(INFO),BYREF(info))
        objects.append(info)
        deadline=time.monotonic()+120
        status=I()
        while True:
            call(info,7,BYREF(status))
            if status.value:
                break
            if time.monotonic()>=deadline:
                call(info,9)
                return False
            time.sleep(.075)
        if status.value!=1:
            return False
        result=I(-1)
        call(op,8,BYREF(result))
        return result.value==0
    finally:
        for obj in reversed(objects):
            if obj:
                call(obj,2)
        for s in strings:
            api.WindowsDeleteString(s)
        uninit=ct.WinDLL('combase').RoUninitialize
        uninit.restype=None
        uninit()


def confirm(hwnd):
    try:
        if hwnd and request(hwnd):
            return True
    except Exception:
        pass
    raise Problem('Windows Hello недоступен или подтверждение отменено. Действие остановлено.')
