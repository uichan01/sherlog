"""Build an explicit ERROR frame from source text, never model-spelled prose.

This supports a small observed grammar, not arbitrary natural-language roles.
The saved DATA regex must still pass full source/template/identifier checks.
"""
import re

from parsing.proposal_fields import IDENTIFIER, NUMBER
from parsing.sampling import PRIVATE


ERROR_FRAME=re.compile(r'^(?:\[(?P<tag>'+IDENTIFIER.pattern+r')\][ \t]*)?ERROR[ \t]*:[ \t]*(?P<body>\S[^\r\n]*)$')
ASSIGNMENT=re.compile(r'(?<![\w])(?P<key>[A-Za-z_]\w*)[ \t]*=[ \t]*(?P<value>[^\s]+)')
RESERVED={'ts','module','submodule','function','subfunction','args','status','level',
          'param_name','param_value','param_unit','recipe','process_type'}


def _literal(text):
    return ''.join(r'[ \t]+' if part.isspace() else re.escape(part)
                   for part in re.split(r'([ \t]+)',text) if part)


def source_error_pattern(messages, observations):
    """Return one source-owned frame only if every owner row agrees.

    Prefix tags require source-confirmed submodule positions. Metadata names
    come from raw assignments; reserved event field names remain metadata.
    Quoted/compound values, overlapping fields, or differing fixed frames
    remain with normal model repair/manual review.
    """
    if not messages or len(messages)!=len(observations):
        return None
    patterns=[]
    for text,fields in zip(messages,observations):
        found=ERROR_FRAME.fullmatch(text)
        if not found:
            return None
        captures=[]
        names=set()

        def add(start,end,name,pattern):
            if any(start<right and left<end for left,right,_,_ in captures):
                return False
            base=name
            index=2
            while name in names:
                name=base+'_'+str(index)
                index+=1
            names.add(name)
            captures.append((start,end,name,pattern))
            return True

        if found['tag']:
            if fields.get('submodule',{}).get('value')!=found['tag']:
                return None
            add(*found.span('tag'),'submodule',IDENTIFIER.pattern)
        body_start=found.start('body')
        for item in ASSIGNMENT.finditer(text,body_start):
            value=item['value']
            if any(char in value for char in '\"\'[]{}(),;'):
                return None  # Don't guess quoted or compound field boundaries.
            key=item['key']
            name='metadata_'+key if key in RESERVED else key
            add(*item.span('value'),name,r'[^\s]+')
        # Known masked identifiers and standalone numbers are variables, not
        # constants in the error frame. No sensor name or physical unit is inferred.
        private_index=0
        for rx in PRIVATE:
            for item in rx.finditer(text,body_start):
                if not IDENTIFIER.fullmatch(item['value']):
                    return None
                private_index+=1
                add(*item.span('value'),'private_id_'+str(private_index),IDENTIFIER.pattern)
        number_index=0
        for item in re.finditer(r'(?<![\w.])'+NUMBER.pattern+r'(?![\w.])',text[body_start:]):
            start,end=body_start+item.start(),body_start+item.end()
            if any(start<right and left<end for left,right,_,_ in captures):
                continue
            number_index+=1
            add(start,end,'error_number_'+str(number_index),NUMBER.pattern)
        parts=['^']
        pos=0
        for start,end,name,pattern in sorted(captures):
            parts.extend((_literal(text[pos:start]),'(?P<'+name+'>'+pattern+')'))
            pos=end
        parts.extend((_literal(text[pos:]),'$'))
        pattern=''.join(parts)
        compiled=re.compile(pattern)
        if not compiled.fullmatch(text):
            return None
        patterns.append(pattern)
    return patterns[0] if len(set(patterns))==1 else None
