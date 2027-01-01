session.forget()

def get(args):
    if args[0].startswith('__'):
        return None
    try:
        obj = globals()[args[0]]
        for k in range(1,len(args)):
            obj = getattr(obj,args[k])
        return obj
    except:
        return None

def get_doc(obj):
    # some built-in types have no docs and return a descriptor instead of text
    doc = getattr(obj, '__doc__', None)
    return doc if isinstance(doc, str) else ''

def get_types(obj):
    # as text, or the view would call the xml method of a helper's class
    bases = getattr(obj, '__bases__', None)
    return str(type(obj)), str(getattr(obj, '__class__', None)), str(bases) if bases else None

def vars():
    """the running controller function!"""
    title = '.'.join(request.args)
    attributes = {}
    if not request.args:
        (doc,keys,t,c,d,value)=('Global variables',globals(),None,None,[],None)
    elif len(request.args) < 3:
        obj = get(request.args)
        if obj is not None:
            doc = get_doc(obj) or 'no documentation'
            keys = dir(obj)
            t, c, d = get_types(obj)

            for key in keys:
                a = getattr(obj,key,None)
                if a and not isinstance(a,DAL):
                    doc1 = get_doc(a)
                    t1, c1, d1 = get_types(a)
                    key = '.'.join(request.args)+'.'+key
                    attributes[key] = (doc1, t1, c1, d1)
        else:
            doc = 'Unknown'
            keys = []
            t = c = d = None
    else:
        raise HTTP(400)
    return dict(
        title=title,
        args=request.args,
        t=t,
        c=c,
        d=d,
        doc=doc,
        attributes=attributes,
    )
