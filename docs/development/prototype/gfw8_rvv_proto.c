/* Feasibility prototype: GF(2^8) region multiply (poly 0x11D, as gf-complete w=8 default and ISA-L)
 * scalar single-table (gf-complete default on RISC-V) vs RVV split-table (SPLIT 8,4) at LMUL 1/2/4.
 * usage: proto <check|bench> <variant: scalar|m1|m2|m4> [bytes] [reps] */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef __riscv_vector
#include <riscv_vector.h>
#endif
static uint8_t gfmul(uint8_t a, uint8_t b){ uint8_t p=0; while(b){ if(b&1)p^=a; a=(uint8_t)((a<<1)^((a&0x80)?0x1d:0)); b>>=1;} return p; }
static uint8_t T[256][256], LO[256][16], HI[256][16];
static void init(void){ for(int a=0;a<256;a++){ for(int b=0;b<256;b++) T[a][b]=gfmul(a,b); for(int n=0;n<16;n++){ LO[a][n]=gfmul(a,n); HI[a][n]=gfmul(a,n<<4);} } }
static void region_scalar(const uint8_t*s,uint8_t*d,uint8_t v,size_t n,int xr){ const uint8_t*t=T[v]; if(xr) for(size_t i=0;i<n;i++) d[i]^=t[s[i]]; else for(size_t i=0;i<n;i++) d[i]=t[s[i]]; }
#ifdef __riscv_vector
#define DEF_RVV(LM) \
static void region_rvv_m##LM(const uint8_t*s,uint8_t*d,uint8_t v,size_t n,int xr){ \
  vuint8m##LM##_t tl=__riscv_vle8_v_u8m##LM(LO[v],16), th=__riscv_vle8_v_u8m##LM(HI[v],16); \
  size_t i=0; \
  if(xr){ while(i<n){ size_t vl=__riscv_vsetvl_e8m##LM(n-i); vuint8m##LM##_t x=__riscv_vle8_v_u8m##LM(s+i,vl); \
    vuint8m##LM##_t il=__riscv_vand_vx_u8m##LM(x,0xf,vl), ih=__riscv_vsrl_vx_u8m##LM(x,4,vl); \
    vuint8m##LM##_t r=__riscv_vxor_vv_u8m##LM(__riscv_vrgather_vv_u8m##LM(tl,il,vl),__riscv_vrgather_vv_u8m##LM(th,ih,vl),vl); \
    r=__riscv_vxor_vv_u8m##LM(r,__riscv_vle8_v_u8m##LM(d+i,vl),vl); __riscv_vse8_v_u8m##LM(d+i,r,vl); i+=vl; } } \
  else { while(i<n){ size_t vl=__riscv_vsetvl_e8m##LM(n-i); vuint8m##LM##_t x=__riscv_vle8_v_u8m##LM(s+i,vl); \
    vuint8m##LM##_t il=__riscv_vand_vx_u8m##LM(x,0xf,vl), ih=__riscv_vsrl_vx_u8m##LM(x,4,vl); \
    vuint8m##LM##_t r=__riscv_vxor_vv_u8m##LM(__riscv_vrgather_vv_u8m##LM(tl,il,vl),__riscv_vrgather_vv_u8m##LM(th,ih,vl),vl); \
    __riscv_vse8_v_u8m##LM(d+i,r,vl); i+=vl; } } }
DEF_RVV(1) DEF_RVV(2) DEF_RVV(4)
#endif
typedef void (*fn_t)(const uint8_t*,uint8_t*,uint8_t,size_t,int);
int main(int argc,char**argv){
  if(argc<3){fprintf(stderr,"usage\n");return 2;}
  init(); fn_t f=region_scalar;
#ifdef __riscv_vector
  if(!strcmp(argv[2],"m1")) f=region_rvv_m1; else if(!strcmp(argv[2],"m2")) f=region_rvv_m2; else if(!strcmp(argv[2],"m4")) f=region_rvv_m4;
#endif
  if(!strcmp(argv[1],"check")){
    size_t lens[]={1,2,15,16,17,31,32,33,63,64,65,127,128,255,256,257,1000,4096,4096+13,8191,16384}; int bad=0; long cases=0;
    uint8_t *S=malloc(1<<15),*D1=malloc(1<<15),*D2=malloc(1<<15); srand(7); for(int i=0;i<(1<<15);i++) S[i]=rand();
    for(int v=0;v<256;v++) for(unsigned li=0;li<sizeof lens/sizeof*lens;li++) for(int off=0;off<4;off++) for(int xr=0;xr<2;xr++){
      size_t n=lens[li]; for(size_t i=0;i<n+64;i++) D1[i]=D2[i]=(uint8_t)(i*31+v);
      region_scalar(S+off,D1+off,v,n,xr); f(S+off,D2+off,v,n,xr); cases++;
      if(memcmp(D1,D2,n+64)){ if(bad<5) fprintf(stderr,"MISMATCH v=%d n=%zu off=%d xor=%d\n",v,n,off,xr); bad++; } }
    printf("%s check: %ld cases, %d mismatches -> %s\n",argv[2],cases,bad,bad?"FAIL":"OK"); return bad?1:0;
  }
  size_t n=argc>3?strtoul(argv[3],0,0):1<<20; int reps=argc>4?atoi(argv[4]):1;
  uint8_t *S=aligned_alloc(64,n+64),*D=aligned_alloc(64,n+64); for(size_t i=0;i<n;i++){S[i]=i*7+3;D[i]=i;}
  for(int r=0;r<reps;r++) f(S,D,(uint8_t)(2+r*37),n,r&1);
  unsigned long h=0; for(size_t i=0;i<n;i+=97) h=h*131+D[i]; printf("%s bench bytes=%zu reps=%d hash=%lx\n",argv[2],n,reps,h); return 0;
}
