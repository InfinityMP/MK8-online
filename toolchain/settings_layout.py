"""Derive the opt-in top-menu layout privately, without writing to game inputs."""
import hashlib
from pathlib import Path
import shutil
import struct
import tempfile

from menu_palettes import PALETTES

MENU_SHA256 = '88333fb16dc2a43e758b3aefca3e455b13a666b46f8229033ac2d111b9ec3b13'
COMMON_SHA256 = '8d371bdfe7235d5652857b4450437aef4b1661d79eb1d1210db7806f2b584902'
LAYOUT_HASH = 0x6ec7bb3c
RELATIVE = Path('settings-menu/romfs/UI/cmn/menu.sarc')
COMMON_RELATIVE = RELATIVE.with_name('common.sarc')
CONTROLLER_RELATIVE = Path('controller-menu/romfs/UI/cmn/common.sarc')
SETTINGS_PAGE = 'cm_Page_SetUI'
JOIN_BUTTONS = ('L', 'R', 'SL', 'SR')
BUTTON_SOURCES = dict(L='L', R='R', SL='L', SR='R', A='A', B='B', X='X', Y='Y',
                      ZL='L', ZR='R', DL='Y', DR='A', DT='X', DB='B', Plus='MP', Minus='MP')
LIMIT = 32 * 1024 * 1024


def name_hash(name):
    value=0
    for c in name.encode('ascii'):
        value=(value*0x65+c)&0xffffffff
    return value


def pack_entries(items):
    """Repack private archives when adding an isolated component."""
    if not 1<=len(items)<=4096:
        raise ValueError('Invalid private archive count')
    names, payload, table = bytearray(), bytearray(), bytearray()
    ordered=sorted(items,key=lambda item:name_hash(item[0]) if isinstance(item[0],str) else item[0])
    for key,data in ordered:
        flags=0
        if isinstance(key,str):
            flags=0x1000000|len(names)//4
            names.extend(key.encode('ascii')+b'\0'); names.extend(bytes(-len(names)%4))
            key=name_hash(key)
        payload.extend(bytes(-len(payload)%0x1000)); lo=len(payload); payload.extend(data)
        table.extend(struct.pack('<4I',key,flags,lo,len(payload)))
    start=(40+len(table)+len(names)+0xfff)&~0xfff
    header=(b'SARC\x14\x00\xff\xfe'+struct.pack('<III',start+len(payload),start,0x100)
            +b'SFAT'+struct.pack('<HHI',12,len(items),0x65)+table+b'SFNT\x08\0\0\0'+names)
    result=header+bytes(start-len(header))+payload
    entries(result)
    return bytes(result)


def sections(data):
    if data[:4] not in (b'FLYT',b'FLAN') or len(data)<20:
        raise ValueError('Invalid Settings layout or animation')
    at=20
    while at<len(data):
        size,=struct.unpack_from('<I',data,at+4)
        if size<8 or at+size>len(data):
            raise ValueError('Invalid Settings layout section')
        yield at,data[at:at+size]
        at+=size


def texture(data, name):
    if data[:4]!=b'BNTX' or len(data)<64:
        raise ValueError('Settings icon requires BNTX')
    count,=struct.unpack_from('<I',data,36); table,=struct.unpack_from('<Q',data,40)
    if not 1<=count<=4096 or table+count*8>len(data):
        raise ValueError('Invalid Settings icon texture table')
    for i in range(count):
        at,=struct.unpack_from('<Q',data,table+i*8)
        if at+120>len(data) or data[at:at+4]!=b'BRTI':
            raise ValueError('Invalid Settings icon descriptor')
        text,=struct.unpack_from('<Q',data,at+96); text+=2
        if text>=len(data) or b'\0' not in data[text:text+128]:
            raise ValueError('Invalid Settings icon name')
        if data[text:data.index(0,text)]!=name.encode('ascii'):
            continue
        size,=struct.unpack_from('<I',data,at+80); mips,=struct.unpack_from('<Q',data,at+112)
        if mips+8>len(data) or struct.unpack_from('<H',data,at+22)[0]!=1:
            raise ValueError('Unexpected Settings icon mip layout')
        pixels,=struct.unpack_from('<Q',data,mips)
        if not size or pixels+size>len(data):
            raise ValueError('Invalid Settings icon pixel bounds')
        return at,pixels,size
    raise ValueError('Settings icon texture not found: '+name)


def rename_texture(data, at, name):
    """Keep the SDK's reversed-bit Patricia dictionary valid after naming the private icon."""
    dictionary,=struct.unpack_from('<Q',data,56)
    if dictionary+8>len(data) or data[dictionary:dictionary+4]!=b'_DIC':
        raise ValueError('Invalid Settings texture dictionary')
    count,=struct.unpack_from('<I',data,dictionary+4)
    if not 1<=count<=4096 or dictionary+8+(count+1)*16>len(data):
        raise ValueError('Invalid Settings texture dictionary size')
    pointer,=struct.unpack_from('<Q',data,at+96)
    old_end=data.index(0,pointer+2)
    encoded=name.encode('ascii')
    if len(encoded)>old_end-pointer-2:
        raise ValueError('Settings texture name exceeds its storage')
    struct.pack_into('<H',data,pointer,len(encoded))
    data[pointer+2:old_end+1]=(encoded+b'\0').ljust(old_end-pointer-1,b'\0')
    pointers=[struct.unpack_from('<Q',data,dictionary+16+i*16)[0] for i in range(count+1)]
    keys=[b'']+[bytes(data[p+2:data.index(0,p+2)])[::-1] for p in pointers[1:]]
    def bit(key,n): return (key[n//8]>>(n%8))&1 if n//8<len(key) else 0
    nodes=[[-1,0,0] for _ in keys]
    for i,key in enumerate(keys[1:],1):
        parent,child=0,nodes[0][1]
        while nodes[parent][0]<nodes[child][0]:
            parent,child=child,nodes[child][1+bit(key,nodes[child][0])]
        other=keys[child]
        different=next((n for n in range(max(len(key),len(other))*8) if bit(key,n)!=bit(other,n)),None)
        if different is None: raise ValueError('Duplicate Settings texture name')
        parent,child=0,nodes[0][1]
        while nodes[parent][0]<nodes[child][0] and nodes[child][0]<different:
            parent,child=child,nodes[child][1+bit(key,nodes[child][0])]
        nodes[i]=[different,child,i] if bit(key,different) else [different,i,child]
        nodes[parent][1 if not parent else 1+bit(key,nodes[parent][0])]=i
    for i,key in enumerate(keys[1:],1):
        parent,child=0,nodes[0][1]
        while nodes[parent][0]<nodes[child][0]:
            parent,child=child,nodes[child][1+bit(key,nodes[child][0])]
        if child!=i: raise ValueError('Settings texture dictionary lookup failed')
    for i,(reference,left,right) in enumerate(nodes):
        struct.pack_into('<IHHQ',data,dictionary+8+i*16,reference&0xffffffff,left,right,pointers[i])


def settings_icon_button(button, source):
    """Copy the game's wrench pixels into a private clone of its small menu button."""
    import re
    old,new='mn_L_SubBtn_00','mn_L_SetBtn_00'
    result=[]
    source_at,source_pixels,source_size=texture(source,'tc_SettingsIcon_Kart^s')
    if struct.unpack_from('<II',source,source_at+36)!=(40,40):
        raise ValueError('Unexpected wrench dimensions')
    for key,_,data in entries(yaz0(button)):
        out=bytearray(data)
        if data[:4]==b'BNTX':
            at,pixels,size=texture(data,'SubBtnIconPlayRecord_00^t')
            if source_size>size:
                raise ValueError('Wrench exceeds private icon storage')
            out[at+16:at+96]=source[source_at+16:source_at+96]
            out[pixels:pixels+source_size]=source[source_pixels:source_pixels+source_size]
            rename_texture(out,at,'tc_SettingsIcon_Kart^s')
        elif data[:4]==b'FLYT':
            if key!=name_hash('blyt/'+old+'.bflyt'):
                raise ValueError('Settings button layout name changed')
            key=name_hash('blyt/'+new+'.bflyt')
            original_name=b'SubBtnIconPlayRecord_00^t\0'
            if out.count(original_name)!=1:
                raise ValueError('Settings icon texture reference changed')
            out=out.replace(original_name,b'tc_SettingsIcon_Kart^s\0'.ljust(len(original_name),b'\0'))
            icons=[pos for pos,s in sections(data) if s[:4]==b'pic1' and s[12:36].split(b'\0')[0]==b'P_Icon_00']
            if len(icons)!=1:
                raise ValueError('Settings button icon pane changed')
            struct.pack_into('<2f',out,icons[0]+76,72,72)
            if len(next(s for pos,s in sections(data) if pos==icons[0]))<100:
                raise ValueError('Settings icon vertex colors missing')
            # pic1: superior esquerdo/direito, inferior esquerdo/direito; manter alpha.
            for corner,shade in enumerate((64,64,40,40)):
                out[icons[0]+84+corner*4:icons[0]+87+corner*4]=bytes((shade,shade,shade))
        elif data[:4]==b'FLAN':
            tags=[tag.decode() for _,s in sections(data) if s[:4]==b'pat1' for tag in re.findall(rb'[A-Za-z_][A-Za-z_0-9]{2,}',s[8:])]
            matches=[tag for tag in tags if name_hash('anim/'+old+'_'+tag+'.bflan')==key]
            if len(matches)!=1:
                raise ValueError('Settings button animation name changed')
            key=name_hash('anim/'+new+'_'+matches[0]+'.bflan')
        result.append((key,bytes(out)))
    packed=pack_entries(result)
    return b'Yaz0'+struct.pack('>I',len(packed))+bytes(8)+b''.join(b'\xff'+packed[i:i+8] for i in range(0,len(packed),8))


def menu_symbols(common):
    """Pack original BC5 blocks into 200x56 sheets matching the title's texture descriptor."""
    from mii_resource_nx import deswizzle, swizzle
    sheets, coordinates, donors = [], {}, {}
    for i,(button,donor) in enumerate(BUTTON_SOURCES.items()):
        if donor not in donors:
            archive='cm_UnderBase_00.szs' if donor=='MP' else 'cm_L_NXBtnIcon'+donor+'_00.szs'
            donors[donor],=[v for _,_,v in entries(yaz0(common[archive])) if v[:4]==b'BNTX']
        data=donors[donor]
        name='NXBtnIcon'+('MP' if donor=='MP' else button)+'_00^t'
        at,start,size=texture(data,name)
        width,height=struct.unpack_from('<II',data,at+36)
        expected=64 if donor=='MP' else 56 if donor in ('L','R') else 40
        if (width,height)!=(expected,40) or struct.unpack_from('<I',data,at+28)[0]!=0x1e01 or data[at+88:at+92]!=bytes((2,2,2,3)):
            raise ValueError('Unexpected common-menu button format: '+name)
        blocks=deswizzle(data[start:start+size],width//4,10,16,struct.unpack_from('<I',data,at+52)[0]&7)
        sheet,cell=divmod(i,3)
        if not cell: sheets.append(bytearray(50*14*16))
        for y in range(10):
            for x in range(width//4):
                # The stock -/+ artwork shares one texture. Exclude the diagonal separator.
                if button=='Minus' and not (1<=x<=6 and 4<=y<=5): continue
                if button=='Plus' and not (10<=x<=14 and 4<=y<=5 or 11<=x<=13 and 2<=y<=7): continue
                src=(y*(width//4)+x)*16
                dst=(y*50+16*cell+x)*16
                sheets[sheet][dst:dst+16]=blocks[src:src+16]
        left=64*cell+(4 if button=='Minus' else 38 if button=='Plus' else 0)
        coordinates[button]=(sheet,left,24 if donor=='MP' else width)
    packed=[(f'SetPad{i}^t',swizzle(data,50,14,16,1)) for i,data in enumerate(sheets)]
    src=next(v for _,_,v in entries(yaz0(common['cm_L_NXBtnIconL_00.szs'])) if v[:4]==b'FLYT')
    mat=next(s for _,s in sections(src) if s[:4]==b'mat1')
    lo,hi=struct.unpack_from('<2I',mat,12)
    material=mat[lo:hi]
    if not material.startswith(b'P_BtnIcon_00\0') or material[44:48]!=bytes((0,0,4,4)):
        raise ValueError('Unexpected common-menu picture material')
    return packed,coordinates,material


def symbol_panes(symbols,slot,flags,first_material):
    for name,(sheet,left,width) in symbols[1].items():
        pic=bytearray(pane(b'pic1',f'P_Map{slot}'+name,visible=False))
        pic[8:12]=flags; pic[8]&=~1
        struct.pack_into('<2f',pic,76,width,40)
        u0,u1=left/200,(left+width)/200
        pic.extend(bytes([255])*16+struct.pack('<HBB8f',first_material+sheet,1,0,u0,0,u1,0,u0,40/56,u1,40/56))
        struct.pack_into('<I',pic,4,len(pic))
        yield pic


def add_symbol_materials(panes,symbols):
    sheets,_,material=symbols
    result=[]
    for s in panes:
        if s[:4] in (b'txl1',b'mat1'):
            count,=struct.unpack_from('<H',s,8)
            offsets=struct.unpack_from(f'<{count}I',s,12)
            base=12 if s[:4]==b'txl1' else 0
            items=[s[base+i:base+j] for i,j in zip(offsets,(*offsets[1:],len(s)-base))]
            if base:
                items=[item.split(b'\0')[0]+b'\0' for item in items]
                if count!=2: raise ValueError('Unexpected title texture count')
            for i,(name,_) in enumerate(sheets):
                if base: items.append(name.encode()+b'\0')
                else:
                    m=bytearray(material); m[:28]=name.encode().ljust(28,b'\0')
                    struct.pack_into('<H',m,44,2+i); items.append(m)
            size=12+4*len(items); out=bytearray(s[:12])
            for item in items:
                out+=struct.pack('<I',size-base); size+=len(item)
            out+=b''.join(items); out+=bytes(-len(out)%4)
            struct.pack_into('<IH',out,4,len(out),len(items)); s=out
        result.append(s)
    return result


def dialog_label(source, *, hints=False, symbols=None):
    """Use the working game-font title control as plain dark text in our native dialog."""
    old='cm_L_Scroll_ListTitle_00'
    new='cm_L_SetHints_00' if hints else 'cm_L_SetLabel_00'
    result=[]
    for key,_,data in entries(yaz0(source)):
        out=bytearray(data)
        if data[:4]==b'FLYT':
            if key!=name_hash('blyt/'+old+'.bflyt'): raise ValueError('Settings dialog label changed')
            key=name_hash('blyt/'+new+'.bflyt')
            panes=[]
            for at,s in sections(data):
                pane=bytearray(s)
                name=s[12:36].split(b'\0')[0]
                if hints:
                    if s[:4]==b'txl1':
                        old_name=b'tc_Check_64x32^r\0'
                        if pane.count(old_name)!=1:
                            raise ValueError('Unexpected Settings checker texture reference')
                        pane=pane.replace(old_name,b'tc_HintGrid^r\0'.ljust(len(old_name),b'\0'))
                    if s[:4]==b'mat1':
                        pane=repeat_hint_checker(s)
                    if name==b'W_Title_00' and s[:4]==b'wnd1':
                        single=bytearray(s)
                        single[12:36]=b'W_HintSingle'.ljust(24,b'\0')
                        double=bytearray(s)
                        double[8]&=~1
                        double[12:36]=b'W_HintDouble'.ljust(24,b'\0')
                        struct.pack_into('<f',double,80,112)
                        # Both frame extents must cover the entire window; the stock center has no checker.
                        struct.pack_into('<2H',double,96,112,112)
                        frame,=struct.unpack_from('<I',double,132)
                        struct.pack_into('<H',double,frame,4)
                        panes.extend([single,double])
                        pane=pane[:84]; pane[:8]=b'pan1'+struct.pack('<I',84)
                    if name==b'T_Title_00' and s[:4]==b'txt1':
                        # Plain tinted quads use the stock window's untextured center material.
                        for i in range(4):
                            panes.append(keycap_pane(i,s[8:12]))
                            for prefix in ('Key','Verb'):
                                label=bytearray(s)
                                label[8]&=~1
                                label[12:36]=f'T_{prefix}{i}'.encode().ljust(24,b'\0')
                                if prefix=='Key':
                                    label[104:112]=bytes((24,30,38,255))*2
                                panes.append(label)
                        for button in JOIN_BUTTONS:
                            panes.append(join_button_pane(button,s[8:12]))
                        if symbols:
                            for slot in range(4):
                                panes.extend(symbol_panes(symbols,slot,s[8:12],5))
                        for i in range(2):
                            plus=bytearray(s)
                            plus[8]&=~1
                            plus[12:36]=f'T_JoinPlus{i}'.encode().ljust(24,b'\0')
                            panes.append(plus)
                    panes.append(pane)
                    continue
                if s[:4]==b'wnd1':
                    # Keep the text's parent visible, with no title ribbon behind it.
                    pane=pane[:84]; pane[:8]=b'pan1'+struct.pack('<I',84); pane[10]=255
                if s[:4]==b'txt1' and name!=b'T_Title_00':
                    pane[8]&=~1
                if s[:4]==b'txt1' and name==b'T_Title_00':
                    if symbols: panes.extend(symbol_panes(symbols,0,s[8:12],4))
                    struct.pack_into('<2f',pane,76,900,160)
                    struct.pack_into('<H',pane,84,160)
                    pane[92]=4
                    pane[104:112]=bytes((30,30,30,255))*2
                    struct.pack_into('<2f',pane,112,30,38)
                panes.append(pane)
            if symbols:
                panes=add_symbol_materials(panes,symbols)
            out=bytearray(data[:20])+b''.join(panes)
            struct.pack_into('<IH',out,12,len(out),len(panes))
        elif data[:4]==b'FLAN':
            if key!=name_hash('anim/'+old+'_Ptn.bflan'): raise ValueError('Settings dialog label animation changed')
            key=name_hash('anim/'+new+'_Ptn.bflan')
        elif data[:4]==b'BNTX':
            if hints: square_hint_checker(out)
            if symbols:
                from ctgp_pack import bntx_add_textures
                out=bntx_add_textures(bytes(out),[(name,'ListTitleSide_00^t',sheet) for name,sheet in symbols[0]])
        result.append((key,bytes(out)))
    packed=pack_entries(result)
    return b'Yaz0'+struct.pack('>I',len(packed))+bytes(8)+b''.join(b'\xff'+packed[i:i+8] for i in range(0,len(packed),8))


def square_hint_checker(data):
    from mii_resource_nx import swizzle
    at,pixels,size=texture(data,'tc_Check_64x32^r')
    if (struct.unpack_from('<I',data,at+28)[0]!=0x1d01 or struct.unpack_from('<2I',data,at+36)!=(32,64) or
        struct.unpack_from('<H',data,at+18)[0]!=0 or struct.unpack_from('<I',data,at+52)[0]&7!=1 or size!=1024):
        raise ValueError('Unexpected Settings checker texture layout')
    # The stock flag motif drifts ten texels over its height; use solid BC4 blocks for the 16px squares.
    light,dark=b'\xff'+bytes(7),bytes(8)
    blocks=b''.join(dark if (x//4+y//4)%2 else light for y in range(16) for x in range(8))
    data[pixels:pixels+size]=swizzle(blocks,8,16,8,1)
    rename_texture(data,at,'tc_HintGrid^r')


def repeat_hint_checker(section):
    count,=struct.unpack_from('<H',section,8)
    if count!=4:
        raise ValueError('Unexpected Settings title material count')
    offsets=struct.unpack_from('<4I',section,12)
    frame=bytearray(section[offsets[-1]:])
    if not frame.startswith(b'W_Title_00LT\0') or frame[44:52]!=bytes((0,0,4,4,1,0,5,4)):
        raise ValueError('Unexpected Settings title checker sampler')
    frame[:28]=b'HintDoubleFrame'.ljust(28,b'\0')
    # Preserve the filter, set the vertical address mode to the same repeat used horizontally.
    frame[51]=frame[50]
    out=bytearray(section[:12])+struct.pack('<5I',*(o+4 for o in offsets),len(section)+4)+section[28:]+frame
    struct.pack_into('<IH',out,4,len(out),5)
    return out


def keycap_pane(index, title_flags):
    out=bytearray(pane(b'pic1',f'P_Key{index}',visible=False))
    out[8:12]=title_flags
    out[8]&=~1
    out.extend(bytes((245,248,250,255))*2+bytes((167,184,195,255))*2+struct.pack('<HBB',2,0,0))
    struct.pack_into('<I',out,4,len(out))
    return out


def join_button_pane(button, title_flags):
    icon=bytearray(pane(b'prt1','P_Join'+button,reference='cm_L_Join'+button,visible=False))
    icon[8:12]=title_flags
    icon[8]&=~1
    struct.pack_into('<2f',icon,76,56,40)
    return icon


def join_button(source, button):
    """Show a fixed, neutral button from the stock player-coloured shoulder component."""
    from ctgp_pack import yaz0_store
    side=button[-1]
    original='cm_L_NXBtnIcon'+side+'_00'
    private='cm_L_Join'+button
    files={k:v for k,_,v in entries(yaz0(source))}
    layout=files[name_hash('blyt/'+original+'.bflyt')]
    (tex_key,tex),=[(k,v) for k,v in files.items() if v[:4]==b'BNTX']
    name='NXBtnIcon'+button+'_00^t'
    descriptor,_,_=texture(tex,name)
    if struct.unpack_from('<2I',tex,descriptor+36)!=(56,40):
        raise ValueError('Unexpected join button dimensions')
    parts=[bytearray(s) for _,s in sections(layout)]
    names,=[s for s in parts if s[:4]==b'txl1']
    if names[8:16]!=struct.pack('<HHI',1,0,4) or names[16:].rstrip(b'\0')!=('NXBtnIcon'+side+'_00^t').encode():
        raise ValueError('Unexpected join button texture list')
    names[16:]=name.encode()+b'\0'
    names.extend(bytes(-len(names)%4))
    struct.pack_into('<I',names,4,len(names))
    pic,=[s for s in parts if s[:4]==b'pic1' and s[8]&1]
    if len(pic)!=136 or pic[12:36].rstrip(b'\0')!=b'P_BtnIcon_00' or struct.unpack_from('<H',pic,100)[0]!=0:
        raise ValueError('Unexpected join button picture')
    struct.pack_into('<2f',pic,68,1,1)
    pic[84:100]=bytes([255])*16
    meta,=[s for s in parts if s[:4]==b'lyt1']
    struct.pack_into('<2f',meta,20,56,40)
    meta[28:]=private.encode()+b'\0'
    meta.extend(bytes(-len(meta)%4))
    struct.pack_into('<I',meta,4,len(meta))
    fixed=bytearray(layout[:20])+b''.join(parts)
    struct.pack_into('<I',fixed,12,len(fixed))
    # The stock pattern animation would switch the selected texture for this material.
    return yaz0_store(pack_entries([(name_hash('blyt/'+private+'.bflyt'),fixed),(tex_key,tex)]))


def yaz0(data):
    if data[:4] != b'Yaz0':
        return data
    if len(data) < 16:
        raise ValueError('Truncated menu Yaz0')
    size, = struct.unpack_from('>I', data, 4)
    if not 0 < size <= LIMIT:
        raise ValueError('Menu Yaz0 exceeds budget')
    out, pos = bytearray(), 16
    try:
        while len(out) < size:
            flags = data[pos]
            pos += 1
            for bit in range(7, -1, -1):
                if len(out) == size:
                    break
                if flags & (1 << bit):
                    out.append(data[pos])
                    pos += 1
                else:
                    a, b = data[pos:pos+2]
                    pos += 2
                    distance, count = ((a & 15) << 8 | b) + 1, a >> 4
                    if count:
                        count += 2
                    else:
                        count = data[pos] + 18
                        pos += 1
                    if distance > len(out) or len(out) + count > size:
                        raise ValueError('Invalid menu Yaz0 backreference')
                    for _ in range(count):
                        out.append(out[-distance])
    except (IndexError, ValueError) as error:
        raise ValueError('Invalid menu Yaz0 stream') from error
    return bytes(out)


def entries(data):
    if len(data) < 40 or len(data) > LIMIT or data[:8] != b'SARC\x14\x00\xff\xfe':
        raise ValueError('Unsupported menu SARC')
    size, start = struct.unpack_from('<II', data, 8)
    count, = struct.unpack_from('<H', data, 26)
    if size != len(data) or data[20:26] != b'SFAT\x0c\x00' or not 1 <= count <= 4096 or 32+16*count+8 > start or start > size:
        raise ValueError('Invalid menu SARC table')
    names = 32 + 16*count + 8
    result = []
    for at in range(32, 32+16*count, 16):
        key, flags, lo, hi = struct.unpack_from('<4I', data, at)
        if not 0 <= lo <= hi <= size-start:
            raise ValueError('Invalid menu SARC entry')
        if flags >> 24:
            offset = names + (flags & 0xffffff)*4
            if not names <= offset < start or b'\0' not in data[offset:start]:
                raise ValueError('Invalid menu SARC name')
            key = data[offset:data.index(0, offset)].decode('ascii')
        result.append((key, at, data[start+lo:start+hi]))
    return result


def replace_entry(data, key, replacement):
    matches = [at for name, at, _ in entries(data) if name == key]
    if len(matches) != 1 or len(replacement) > LIMIT:
        raise ValueError('Menu SARC boundary changed')
    start, = struct.unpack_from('<I', data, 12)
    out = bytearray(data)
    out.extend(bytes((-len(out)) % 0x1000))
    lo = len(out) - start
    out.extend(replacement)
    struct.pack_into('<II', out, matches[0]+8, lo, lo+len(replacement))
    struct.pack_into('<I', out, 8, len(out))
    entries(out)
    return bytes(out)


def add_button(data):
    if data[:8] != b'FLYT\xff\xfe\x14\x00' or len(data) < 20:
        raise ValueError('Unsupported top-menu layout')
    size, count = struct.unpack_from('<IH', data, 12)
    if size != len(data):
        raise ValueError('Invalid top-menu layout size')
    pos, sections = 20, []
    while pos < size:
        if pos + 8 > size:
            raise ValueError('Truncated top-menu section')
        length, = struct.unpack_from('<I', data, pos+4)
        if length < 8 or pos+length > size:
            raise ValueError('Invalid top-menu section')
        sections.append(data[pos:pos+length])
        pos += length
    if len(sections) != count:
        raise ValueError('Invalid top-menu section count')
    buttons = [s for s in sections if s[:4] == b'prt1' and s[12:36].split(b'\0')[0].startswith(b'L_SubBtn_')]
    if len(buttons) != 7 or any(s[12:36].split(b'\0')[0] == b'L_SubBtn_07' for s in sections):
        raise ValueError('Unexpected top-menu buttons')
    template, = [s for s in buttons if s[12:36].split(b'\0')[0] == b'L_SubBtn_02']
    new = bytearray(template)
    new[12:36] = b'L_SubBtn_07'.ljust(24, b'\0')
    struct.pack_into('<f', new, 44, -128.0)
    if b'mn_L_SubBtn_00\0' in new:
        new=new.replace(b'mn_L_SubBtn_00\0',b'mn_L_SetBtn_00\0')
        if new[96:120].split(b'\0')[0]!=b'P_Icon_00' or struct.unpack_from('<I',new,124)[0]!=352:
            raise ValueError('Settings icon override changed')
        struct.pack_into('<I',new,124,0)
    for button in buttons:
        at=sections.index(button); shifted=bytearray(button)
        struct.pack_into('<f',shifted,44,struct.unpack_from('<f',button,44)[0]+90)
        sections[at]=bytes(shifted)
    last = next(i for i,s in enumerate(sections) if s[:4]==b'prt1' and s[12:36].split(b'\0')[0]==b'L_SubBtn_05')
    sections.insert(last+1, bytes(new))
    header = bytearray(data[:20])
    struct.pack_into('<IH', header, 12, 20+sum(map(len, sections)), count+1)
    return bytes(header) + b''.join(sections)


def pane(kind, name, x=0, y=0, reference=None, visible=True, scale=1):
    out = bytearray(84)
    out[:4] = kind
    out[8:12] = bytes((3 if visible else 2, 0, 255, 0))
    out[12:36] = name.encode().ljust(24, b'\0')
    struct.pack_into('<3f', out, 44, x, y, 0)
    struct.pack_into('<4f', out, 68, scale, scale, 1280, 720)
    if reference:
        out.extend(struct.pack('<I2f', 0, 1, 1)+reference.encode()+b'\0')
        out.extend(bytes(-len(out) % 4))
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)


def dialog_button(source):
    """O rótulo legível acompanha a escala/animação do botão nativo, na cópia privada."""
    import re
    old,new='cm_L_WinBtn_00','cm_L_SetBtn_00'
    result=[]
    for key,_,data in entries(yaz0(source)):
        if data[:4]==b'FLYT':
            if key!=name_hash('blyt/'+old+'.bflyt'): raise ValueError('Settings dialog button changed')
            parts=[bytearray(s) for _,s in sections(data)]
            parents=[i for i,s in enumerate(parts) if s[:4]==b'pan1' and s[12:36].split(b'\0')[0]==b'N_WinBtn_00']
            labels=[s for s in parts if s[:4]==b'txt1' and s[12:36].split(b'\0')[0]==b'T_BtnText_00']
            if len(parents)!=1 or len(labels)!=1 or parents[0]+1>=len(parts) or parts[parents[0]+1][:4]!=b'pas1':
                raise ValueError('Settings dialog button hierarchy changed')
            labels[0][8]&=~1
            depth=0
            for end in range(parents[0]+1,len(parts)):
                if parts[end][:4]==b'pas1': depth+=1
                if parts[end][:4]==b'pae1': depth-=1
                if depth==0: break
            if depth or parts[end][:4]!=b'pae1': raise ValueError('Settings dialog button tree unbalanced')
            parts.insert(end,pane(b'prt1','L_SettingsLabel',y=25,reference='cm_L_SetLabel_00'))
            out=bytearray(data[:20])+b''.join(parts)
            struct.pack_into('<IH',out,12,len(out),len(parts))
            data=bytes(out); key=name_hash('blyt/'+new+'.bflyt')
        elif data[:4]==b'FLAN':
            tags=[t.decode() for _,s in sections(data) if s[:4]==b'pat1' for t in re.findall(rb'[A-Za-z_][A-Za-z_0-9]{1,}',s[8:])]
            matches=[t for t in tags if name_hash('anim/'+old+'_'+t+'.bflan')==key]
            if len(matches)!=1: raise ValueError('Settings dialog button animation changed')
            key=name_hash('anim/'+new+'_'+matches[0]+'.bflan')
        result.append((key,data))
    packed=pack_entries(result)
    return b'Yaz0'+struct.pack('>I',len(packed))+bytes(8)+b''.join(b'\xff'+packed[i:i+8] for i in range(0,len(packed),8))


def theme_panes():
    # The same untextured vertex-color material used by the private controller keycaps.
    material = b'MenuTint'.ljust(28, b'\0') + bytes.fromhex('00000000 00020408 00000000 ffffffff')
    table = b'mat1' + struct.pack('<IHHI', 16 + len(material), 1, 0, 16) + material
    panels = []
    for name, (left, right, _) in PALETTES.items():
        quad = bytearray(pane(b'pic1', 'P_' + name, visible=False))
        # MK8 presents these vertex colors in linear space. Encode sRGB before
        # tinting the checker so the authored dark colors survive presentation.
        for rgb in (left, right, left, right):
            for channel in bytes.fromhex(rgb):
                v = channel / 255
                quad.append(round(255 * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)))
            quad.append(164)
        quad.extend(struct.pack('<HBB', 0, 0, 0))
        struct.pack_into('<I', quad, 4, len(quad))
        panels.append(quad)
    return table, panels


def add_page(data, container=False):
    """Own layout tree referencing the game's shared selector parts."""
    pos, sections, depth, root_end = 20, [], 0, None
    while pos < len(data):
        size, = struct.unpack_from('<I', data, pos+4)
        if size < 8 or pos+size > len(data):
            raise ValueError('Invalid Settings layout tree')
        section = data[pos:pos+size]
        if section[:4] == b'pas1':
            depth += 1
        elif section[:4] == b'pae1':
            depth -= 1
            if depth == 0:
                if root_end is not None:
                    raise ValueError('Multiple Settings layout roots')
                root_end = len(sections)
            if depth < 0:
                raise ValueError('Unbalanced Settings layout tree')
        sections.append(section)
        pos += size
    if not depth and root_end is None:
        roots = [i for i,s in enumerate(sections) if s[:4]==b'pan1' and s[12:36].split(b'\0')[0]==b'RootPane']
        if len(roots)==1 and not any(s[:4] in (b'pas1',b'pae1',b'prt1') for s in sections):
            at=roots[0]+1
            sections[at:at]=[b'pas1\x08\0\0\0',b'pae1\x08\0\0\0']
            root_end=at+1
    if depth or root_end is None or b'N_Settings' in data or b'L_SettingsRoot' in data:
        raise ValueError('Unexpected Settings layout root')
    own = [pane(b'pan1', 'N_Settings', visible=False), b'pas1\x08\0\0\0',
           pane(b'prt1', 'L_SettingsBG', reference='cm_L_Scroll_List_BG'),
           pane(b'prt1', 'L_SettingsTitle', y=270, reference='cm_L_Scroll_ListTitle_00'),
           pane(b'prt1', 'L_SettingsHint', y=-235, reference='cm_L_SetHints_00', scale=0.55)]
    own += [pane(b'prt1', 'L_SettingsRow0', y=150, reference='cm_L_Scroll_List_00')]
    own += [pane(b'prt1', f'L_SettingsRow{i}', y=60-(i-1)*60, reference='cm_L_Scroll_List_01') for i in range(1,9)]
    own += [pane(b'prt1', 'L_SettingsScroll', x=470, y=-60, reference='cm_L_ScrollBar_00', scale=0.5)]
    own += [pane(b'prt1', 'L_SettingsBack', x=-460, y=-280, reference='cm_L_BackBtn_00'), b'pae1\x08\0\0\0']
    own += [pane(b'pan1','N_SettingsPopup',visible=False),b'pas1\x08\0\0\0',
            pane(b'prt1','L_SettingsDialog',reference='cm_Window_00'),
            pane(b'prt1','L_SettingsQuestion',y=60,reference='cm_L_SetLabel_00'),
            pane(b'prt1','L_SettingsYes',x=-200,y=-195,reference='cm_L_SetBtn_00'),
            pane(b'prt1','L_SettingsNo',x=200,y=-195,reference='cm_L_SetBtn_00'),
            pane(b'prt1','L_SettingsCursor',reference='cm_L_BtnCursor_00'),b'pae1\x08\0\0\0']
    if container:
        own = [pane(b'prt1', 'L_SettingsRoot', reference=SETTINGS_PAGE)]
    else:
        if any(section[:4] == b'mat1' for section in sections):
            raise ValueError('Unexpected material in the private Settings page')
        material, panels = theme_panes()
        own[3:3] = panels  # Above the stock checker and below all controls.
    sections[root_end:root_end] = own
    if not container:
        first_pane = next(i for i, section in enumerate(sections) if section[:4] in (b'pan1', b'pas1'))
        sections.insert(first_pane, material)
    header = bytearray(data[:20])
    struct.pack_into('<IH', header, 12, 20+sum(map(len, sections)), len(sections))
    return bytes(header)+b''.join(sections)


def prepare(romfs, output):
    original = Path(romfs)/'UI/cmn/menu.sarc'
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != MENU_SHA256:
        raise ValueError('Settings button requires verified MK8 4.0.1 menu assets')
    common = (Path(romfs)/'UI/cmn/common.sarc').read_bytes()
    if hashlib.sha256(common).hexdigest() != COMMON_SHA256:
        raise ValueError('Settings page requires verified MK8 4.0.1 common assets')
    target = Path(output)/RELATIVE
    if target.resolve() == original.resolve():
        raise ValueError('Settings layout must not overwrite the original')
    Path(output).mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output).free < 4*1024**3:
        raise ValueError('Settings layout requires the 4 GiB free reserve')
    nested, = [value for key, _, value in entries(data) if key == 'mn_TopMenuNX_00.szs']
    nested = yaz0(nested)
    layout, = [value for key, _, value in entries(nested) if key == LAYOUT_HASH]
    nested = replace_entry(nested, LAYOUT_HASH, add_button(layout))
    packed = b'Yaz0' + struct.pack('>I', len(nested)) + bytes(8)
    packed += b''.join(b'\xff'+nested[i:i+8] for i in range(0, len(nested), 8))
    result = replace_entry(data, 'mn_TopMenuNX_00.szs', packed)
    original_button,=[v for k,_,v in entries(data) if k=='mn_L_SubBtn_00.szs']
    icons,=[v for k,_,v in entries(data) if k=='mn_CompeInfo_00.szs']
    icons,=[v for k,_,v in entries(yaz0(icons)) if v[:4]==b'BNTX']
    result=pack_entries([(k,v) for k,_,v in entries(result)]+[('mn_L_SetBtn_00.szs',settings_icon_button(original_button,icons))])
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix('.tmp')
    race = original.with_name('race.sarc')
    if race.is_file():
        from camera_layout import prepare as prepare_camera
        result, race_layout = prepare_camera(result, common, race)
        temporary = target.with_name('race.tmp')
        temporary.write_bytes(race_layout)
        temporary.replace(target.with_name('race.sarc'))
    temp.write_bytes(result)
    temp.replace(target)
    common_parts = {k: v for k, _, v in entries(common)}
    # The game also instantiates the dummy on unrelated pages. Give only the Settings owner the extra panes.
    for source, destination, container in [('cm_Page_Dummy', SETTINGS_PAGE, False),
                                            ('cm_Page_Cursor', 'cm_Page_Cursor', True),
                                            ('cm_Page_Fader', 'cm_Page_Fader', True)]:
        parts = {k: v for k, _, v in entries(yaz0(common_parts[source + '.szs']))}
        layout = parts.pop(name_hash('blyt/' + source + '.bflyt'))
        parts[name_hash('blyt/' + destination + '.bflyt')] = add_page(layout, container)
        nested = pack_entries(list(parts.items()))
        packed = b'Yaz0' + struct.pack('>I', len(nested)) + bytes(8)
        packed += b''.join(b'\xff'+nested[i:i+8] for i in range(0, len(nested), 8))
        common_parts[destination + '.szs'] = packed
    symbols=menu_symbols(common_parts)
    common_parts['cm_L_SetLabel_00.szs'] = dialog_label(common_parts['cm_L_Scroll_ListTitle_00.szs'],symbols=symbols)
    common_parts['cm_L_SetHints_00.szs'] = dialog_label(common_parts['cm_L_Scroll_ListTitle_00.szs'], hints=True,symbols=symbols)
    for button in JOIN_BUTTONS:
        common_parts['cm_L_Join'+button+'.szs']=join_button(common_parts['cm_L_NXBtnIcon'+button[-1]+'_00.szs'],button)
    common_parts['cm_L_SetBtn_00.szs'] = dialog_button(common_parts['cm_L_WinBtn_00.szs'])
    common = pack_entries(list(common_parts.items()))
    common_target = Path(output)/COMMON_RELATIVE
    temp = common_target.with_suffix('.tmp')
    temp.write_bytes(common)
    temp.replace(common_target)
    # Missing-player enrollment uses the shared panes without enabling the Settings wrench.
    controller = Path(output)/CONTROLLER_RELATIVE
    controller.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=controller.parent) as folder:
        pending = Path(folder)/controller.name
        try:
            pending.hardlink_to(common_target)
        except OSError:
            pending.write_bytes(common)
        pending.replace(controller)
    return target


def combine_pack_menu(settings, pack):
    """The verified CTGP import changes only the cup-button archive in menu.sarc."""
    name = 'mn_L_CupSlctBtn_00.szs'
    buttons = [value for key, _, value in entries(pack) if key == name]
    if len(buttons) != 1:
        raise ValueError('CTGP cup-button archive missing or duplicated')
    return replace_entry(settings, name, buttons[0])


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Combine verified private Settings and CTGP menus for launch.')
    parser.add_argument('settings', type=Path)
    parser.add_argument('pack', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = combine_pack_menu(args.settings.read_bytes(), args.pack.read_bytes())
    target = args.output/'UI/cmn/menu.sarc'
    common = args.settings.with_name('common.sarc')
    if target.resolve() in (args.settings.resolve(), args.pack.resolve()):
        raise ValueError('Combined layout must not overwrite its inputs')
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < 4*1024**3:
        raise ValueError('Combined layout requires the 4 GiB free reserve')
    temporary = target.with_suffix('.tmp')
    temporary.write_bytes(result)
    temporary.replace(target)
    shutil.copyfile(common, target.with_name('common.sarc'))
    race = common.with_name('race.sarc')
    if race.is_file():
        shutil.copyfile(race, target.with_name('race.sarc'))
