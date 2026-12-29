#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile selected functions directly from src/dedup.c with a mock backend.
No access to a volume; no full libntfs/FUSE linkage.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import sys
import zlib
import struct
import argparse
import re
from generate_fixtures import write_fixtures

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
prelude = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>
#include <ctype.h>
#include <errno.h>
#include <assert.h>
#include <sys/types.h>
typedef uint8_t u8;
typedef uint16_t u16, le16;
typedef uint32_t u32, le32;
typedef uint64_t u64, le64;
typedef int32_t s32;
typedef int64_t s64;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
#define le16_to_cpu(x) (x)
#define le32_to_cpu(x) (x)
#define le64_to_cpu(x) (x)
#define cpu_to_le32(x) (x)
#define const_cpu_to_le32(x) (x)
#define AT_DATA 0x80
typedef uint16_t ntfschar;
typedef struct { u8 bytes[16]; } GUID;
typedef struct { le32 reparse_tag; le16 reparse_data_length, reserved; u8 reparse_data[]; } REPARSE_POINT;
typedef struct { int unused; } ntfs_volume;
typedef struct { ntfs_volume *vol; s64 data_size; s64 mft_no; } ntfs_inode;
typedef struct { int unused; } ntfs_attr;
#define ntfs_log_error(...) ((void)0)
static int ntfs_guid_to_mbs(const GUID *g,char *s) {
 const u8 expected[16]={0x11,0x11,0x11,0x11,0x22,0x22,0x33,0x43,0x84,0x44,0x55,0x55,0x55,0x55,0x55,0x55};
 assert(!memcmp(g,expected,16)); strcpy(s,"11111111-2222-4333-8444-555555555555"); return 1;
}
static void put32(u8 *p,u32 x) { memcpy(p,&x,4); }
static void put16(u8 *p,u16 x) { memcpy(p,&x,2); }
static void put64(u8 *p,u64 x) { memcpy(p,&x,8); }
'''
parser_stubs = r'''
static int calls, fault, short_segment, ids[8];
static s32 dedup_read_from_entry(ntfs_inode *ni,const char *guid,
 const struct DEDUP_REPARSE_ENTRY *e,char *buf,size_t size,off_t offset) {
 (void)ni; assert(!strcmp(guid,"11111111-2222-4333-8444-555555555555"));
 assert((u64)offset>=mergele64(e->part_begin_high,e->part_begin_low));
 assert((u64)offset+size<=mergele64(e->part_end_high,e->part_end_low));
 assert(e->id == ((e->num==0x302 || e->num==0x304) ? 0x20000 : 0x10000));
 assert(calls<8); ids[calls++]=e->num;
 if(fault && calls==2) return -EIO;
 memset(buf,e->num&255,size); return short_segment ? (s32)size-1 : (s32)size;
}
'''
parser_tests = r'''
static void recrc(u8 *b,size_t n) {
 u32 dsz; memcpy(&dsz,b+0x118,4);
 put32(b+0x114,crc32(b+0x118,dsz-8));
 put32(b+0x10,crc32(b+0x14,n-4-0x14));
 put32(b+n-4,crc32(b+8,n-12));
}
static u8 *load(const char *p,size_t *n) {
 FILE *f=fopen(p,"rb"); assert(f); fseek(f,0,SEEK_END); *n=ftell(f);
 rewind(f); u8 *b=malloc(*n); assert(fread(b,1,*n,f)==*n); fclose(f); return b;
}
static int read_at(ntfs_inode *ni,u8 *b,char *out,size_t n,off_t off) {
 calls=0; return dedup_read_0103(ni,(REPARSE_POINT *)b,out,n,off);
}
int main(int argc,char **argv) {
 assert(argc==3);
 size_t n; char out[64]; u8 *b=load(argv[1],&n);
 ntfs_inode ni={.data_size=0x1357900,.mft_no=1};
 GUID g; const u8 *e; size_t count;
 assert(!dedup103_parse((REPARSE_POINT*)b,&g,&e,&count,ni.data_size));
 assert(count==1 && e==b+0x144);
 assert(read_at(&ni,b,out,16,0)==16 && calls==1 && ids[0]==0x101);
 assert(read_at(&ni,b,out,16,ni.data_size-1)==1 && calls==1);
 assert(read_at(&ni,b,out,16,ni.data_size)==0 && !calls);
 free(b); b=load(argv[2],&n); ni.data_size=0x110000000LL;
 assert(!dedup103_parse((REPARSE_POINT*)b,&g,&e,&count,ni.data_size));
 assert(count==5 && e==b+0x144);
 u16 expected[]={0x201,0x302,0x203,0x304,0x205};
 for(int i=0;i<5;i++){
  assert(read_at(&ni,b,out,16,(off_t)i*0x40000000LL)==16 && calls==1 && ids[0]==expected[i]);
  if(i) {
   assert(read_at(&ni,b,out,16,(off_t)i*0x40000000LL-8)==16 && calls==2);
   assert(ids[0]==expected[i-1] && ids[1]==expected[i]);
   for(int j=0;j<16;j++) assert((u8)out[j]==(u8)expected[i-(j<8)]);
  }
 }
 assert(read_at(&ni,b,out,16,ni.data_size-1)==1 && calls==1 && ids[0]==expected[4]);
 assert(read_at(&ni,b,out,16,ni.data_size)==0 && !calls);
 assert(read_at(&ni,b,out,0,0)==0 && !calls);
 short_segment=1; assert(read_at(&ni,b,out,16,0)==-EIO && calls==1); short_segment=0;
 fault=1; assert(read_at(&ni,b,out,16,0x40000000LL-8)==-EIO && calls==2); fault=0;
 assert(read_at(&ni,b,out,16,-1)==-EINVAL && !calls);
 // Mutate and recalculate CRCs so semantic validation, not just CRC, is tested.
 u8 *copy=malloc(n); memcpy(copy,b,n);
 copy[20]^=1; assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 memcpy(copy,b,n); put32(copy+0x60,0xffffffffU);
 put32(copy+0x10,crc32(copy+0x14,n-4-0x14)); put32(copy+n-4,crc32(copy+8,n-12));
 assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 memcpy(copy,b,n); put64(copy+0x144+64+56,0x40000001ULL); recrc(copy,n);
 assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 memcpy(copy,b,n); put16(copy+0x132,319); recrc(copy,n);
 assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 memcpy(copy,b,n); put32(copy+0x144+24,7); recrc(copy,n);
 assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 // All possible declared truncations within the allocated input.
 for(size_t j=0;j<n-8;j++) {
  memcpy(copy,b,n); put16(copy+4,j);
  assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 }
 // Test many arbitrary single-byte mutations incl. outer/inner CRC fields.
 for(size_t j=8;j<n;j++){
  memcpy(copy,b,n); copy[j]^=1;
  assert(read_at(&ni,copy,out,16,0)<0 && !calls);
 }
 free(copy); free(b); puts("parser: synthetic fixtures, 5 segments, all 4 boundaries, EOF, short I/O, fault, malformed metadata PASS");
}
'''
lower_stubs = r'''
static ntfs_volume volume;
static ntfs_inode inode={.vol=&volume,.mft_no=1};
static ntfs_attr attr;
static u8 *stream;
static size_t stream_len;
static int missing_attr, missing_inode, short_read, data_fault, fetch_calls;
static ntfs_attr *ntfs_attr_open(ntfs_inode *n,int t,ntfschar *s,int l) {
 (void)n;(void)t;(void)s;(void)l; return missing_attr?NULL:&attr;
}
static void ntfs_attr_close(ntfs_attr *a){(void)a;}
static s64 ntfs_attr_pread(ntfs_attr *a,s64 off,s64 n,void *b) {
 (void)a; if(off<0||n<0||(u64)off+(u64)n>stream_len)return -1;
 if(short_read && off>4096) return n-1;
 memcpy(b,stream+off,n);return n;
}
static u32 search_index_stream(ntfs_attr *a,le32 n){(void)a;(void)n;return 0;}
static void *malloc_maxed(size_t n,int line){(void)line; return n<=MAXMEM?malloc(n):NULL;}
static ntfs_inode *ntfs_pathname_to_inode(ntfs_volume *v,ntfs_inode *d,const char *p){
 (void)v;(void)d;(void)p;return missing_inode?NULL:&inode;
}
static ntfs_inode *dedup_lookup_name(ntfs_inode *n,u32 id,ntfschar *name){
 (void)n;(void)id;(void)name;fetch_calls++;return &inode;
}
static void ntfs_inode_close(ntfs_inode *n){(void)n;}
static int dedup_pread_data(ntfs_attr *a,off_t pos,u32 off,
 const struct DEDUP_SMAP_ENTRY *e,size_t size,char *buf){
 (void)a;(void)off;(void)e; if(data_fault)return -EIO;
 assert(pos>=0 && pos+(off_t)size<=16);
 memset(buf,0x5a,size);return (int)size;
}
static s32 dedup_pread_compressed(ntfs_attr *a,off_t pos,u32 off,
 const struct DEDUP_SMAP_ENTRY *e,u64 prev,size_t size,char *buf){
 (void)prev;return dedup_pread_data(a,pos,off,e,size,buf);
}
'''
lower_tests = r'''
int main(void){
 assert(sizeof(struct DEDUP_CKHR_STREAM)==104);
 assert(sizeof(struct DEDUP_SMAP_ENTRY)==64);
 const int count=1025;
 const size_t base=128;
 u64 begin=0x100000000ULL,end=begin+count*16;
 struct DEDUP_REPARSE_ENTRY e={.num=7,.id=8,.offset=base,
  .size_smap=8+count*64,.part_begin_high=1,.part_end_high=1,.part_end_low=count*16};
 stream_len=base+104+8+count*64;stream=calloc(1,stream_len);
 struct DEDUP_CKHR_STREAM *h=(void*)(stream+base);
 h->magic=CKHR_MAGIC; h->num=e.num;h->payload_size=e.size_smap;
 struct DEDUP_SMAP *m=(void*)(stream+base+104);m->magic=SMAP_MAGIC;
 // Use byte address arithmetic for the variable-length mock array.
 struct DEDUP_SMAP_ENTRY *entries=(void*)(stream+base+112);
 for(int i=0;i<count;i++){entries[i].data_end=begin+(i+1)*16;entries[i].data_size=16;}
 char out[64];const char *guid="dummy";
 assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin)==16);
 fetch_calls=0;
 assert(dedup_read_from_entry(&inode,guid,&e,out,64,begin+512*16-8)==64);
 assert(fetch_calls==2);
 fetch_calls=0;
 assert(dedup_read_from_entry(&inode,guid,&e,out,64,begin+1023*16-8)==40);
 for(int i=0;i<40;i++)assert(out[i]==0x5a);
 assert(dedup_read_from_entry(&inode,guid,&e,out,16,end)==0);
 missing_attr=1;assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin)==-EIO);missing_attr=0;
 missing_inode=1;assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin)==-EIO);missing_inode=0;
 short_read=1;assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin+1024*16)==-EIO);short_read=0;
 data_fault=1;assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin)==-EIO);data_fault=0;
 entries[1024].data_end=entries[1023].data_end;
 assert(dedup_read_from_entry(&inode,guid,&e,out,16,begin+1024*16)==-EIO);
 free(stream);puts("lower: real C window paging, partial final page, >4GiB offsets, EOF, short I/O, missing attr/inode, data error PASS");
}
'''
def run(name, code, args):
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/f"{name}.c"; exe=Path(d)/name
        src.write_text(code)
        subprocess.run([os.environ.get("CC","gcc"),"-std=gnu11","-g","-O1",
                        "-Wall","-Wextra","-Wno-unused-function","-Wno-unused-variable",
                        "-fsanitize=address,undefined","-fno-omit-frame-pointer","-no-pie",
                        str(src),"-o",str(exe)],check=True)
        env=os.environ.copy()
        env["UBSAN_OPTIONS"]=env.get("UBSAN_OPTIONS","") + ":halt_on_error=1"
        env["ASAN_OPTIONS"]=env.get("ASAN_OPTIONS","") + ":halt_on_error=1"
        subprocess.run([str(exe),*map(str,args)],check=True,env=env)
def extract(source, pattern, label):
    matches = list(re.finditer(pattern, source, re.M | re.S))
    if len(matches) != 1:
        raise ValueError(f"{label}: expected exactly one matching source block")
    return matches[0].group(0) + "\n"

def function(source, name):
    return extract(source, rf"^static [^\n;{{}}]*\b{re.escape(name)}\([^;{{}}]*?\)\s*{{.*?^}}", name)

def production_defs(source):
    blocks = []
    for name in ("MAXSMAP", "MAXMEM", "MAXPATHSTORE", "MAXFILESTORE",
                 "SMAP_MAGIC", "CKHR_MAGIC", "mergele64"):
        blocks.append(extract(source, rf"^#define {name}[^\n]*", name))
    for name in ("DEDUP_REPARSE_ENTRY", "DEDUP_CKHR_STREAM",
                 "DEDUP_SMAP_ENTRY", "DEDUP_SMAP"):
        blocks.append(extract(source, rf"^struct {name}\s*{{.*?^}}[ \t]*;", name))
    blocks.append(extract(source, r"^static const u32 crcvals\[256\]\s*=\s*{.*?^}[ \t]*;", "crcvals"))
    blocks.append(function(source, "crc32"))
    return "".join(blocks)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, default=ROOT/"src"/"dedup.c")
    args = ap.parse_args()
    if sys.byteorder != "little":
        raise SystemExit("test harness currently supports little-endian hosts")
    source = args.source.read_text()
    defs = production_defs(source)
    parser = extract(source, r"^#define DEDUP103_FERP[^\n]*\n.*?^static int dedup_read_0103\([^;{}]*?\)\s*{.*?^}", "0x0103 parser")
    lower = "".join(function(source, name) for name in (
        "dedup_fetch_further", "dedup_fetch_ckhr", "dedup_fetch_stream",
        "dedup_get_data", "dedup_read_from_entry"))
    with tempfile.TemporaryDirectory() as d:
        f = write_fixtures(d)
        for x in f:
            b = x.read_bytes()
            assert len(b) == 8 + struct.unpack_from("<H", b, 4)[0]
            assert zlib.crc32(b[8:-4]) == struct.unpack_from("<I", b, len(b)-4)[0]
        run("parser", prelude + defs + parser_stubs + parser + parser_tests, f)
        run("lower", prelude + defs + lower_stubs + lower + lower_tests, [])
