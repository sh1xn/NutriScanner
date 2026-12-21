"""Presentation-only normalization. Never feeds user-entered portions into scores."""
import re
import basket_scoring as bs

MEASURE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(mg|grams?|gm|g|ml|kg|l)\b', re.I)

def measure(text):
    m = MEASURE.search(str(text or ''))
    if not m: return None, None
    n = float(m[1].replace(',', '.')); u = m[2].lower()
    if u == 'mg': n /= 1000
    if u in ('kg','l'): n *= 1000
    return (n, 'ml' if u in ('ml','l') else 'g') if 0 < n <= 1000 else (None,None)

def serving_measure(text, context):
    n,u = measure(text)
    if n: return n,u
    for line in str(context or '').splitlines():
        if re.search(r'\b(?:serving\s*size|1\s+serving\s*=|per\s+serving\s*[:=])',line,re.I):
            n,u=measure(re.sub(r'per\s*100\s*(?:g|ml)\b','',line,flags=re.I))
            if n: return n,u
    return None,None

def scanner_nutrition(data):
    rows=data.get('rows') or []; context=data.get('text',''); size,unit=serving_measure(data.get('serving_size'),context)
    row_context='\n'.join(str(r.get('label',''))+' '+str(r.get('value','')) for r in rows)
    basis_units=set('ml' if x.lower()=='ml' else 'g' for x in re.findall(r'\bper\s*100\s*(ml|g|gm|grams?)\b',context+'\n'+row_context,re.I))
    basis=next(iter(basis_units)) if len(basis_units)==1 else (unit if not basis_units else None)
    mismatch=bool(size and basis and unit!=basis) or len(basis_units)>1
    # For an explicit mismatch, suppress normalization entirely rather than mixing mass and volume.
    ex=bs.extract_label(rows, f'{size:g} {unit}' if size and not mismatch else '', context, ocr_mode=not data.get('ai_used'),strict_basis=True) if not mismatch else {'nutrients':{},'warnings':[],'printed_serving':{}}
    items=[]
    for key,label,u in bs.NUTRIENT_META:
        n=ex['nutrients'].get(key); printed=ex.get('printed_serving',{}).get(key)
        if n or printed:
            items.append({'key':key,'label':label,'unit':u,'per100':n['per100'] if n else None,'per_serving':n['per_serving'] if n else printed[0], 'upper_bound':n['upper_bound'] if n else printed[1]})
    warnings=ex['warnings'][:]
    if mismatch: warnings.append('Mass and volume measurements cannot be combined without a known density. See the original label.')
    if not items and not mismatch: warnings.append('The nutrition basis could not be confirmed. See the original label.')
    return {'size':size if not mismatch else None,'unit':basis or unit or 'g','items':items,'warnings':warnings,'basis_confirmed':bool(ex.get('basis_confirmed')),'unit_mismatch':mismatch}
