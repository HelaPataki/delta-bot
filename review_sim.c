// перебор: сделки + конфигурации → медиана лог-роста по 4 полугодиям и по 2 годам. Логика = sim() из reserve_check.py
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define MS 32
#define MT 6000
#define SD 400
typedef long long ll; int n,ns,cal[MS],isnews; int st[MT],co[MT],pe[MT]; ll a[MT],b[MT]; double r[MT]; static double dr[SD][MT],zz[SD][MT];
static unsigned long long x=88172645463325252ULL; static double rnd(){x^=x<<13;x^=x>>7;x^=x<<17;return (x>>11)*(1.0/9007199254740992.0);}
static double *zc; static int *cst; static double *cpr; static int cmpi(const void*p,const void*q){int i=*(int*)p,j=*(int*)q; if(a[i]!=a[j])return a[i]<a[j]?-1:1; double u=cpr[st[i]],v=cpr[st[j]]; if(u!=v)return u<v?-1:1; return zc[i]<zc[j]?-1:zc[i]>zc[j];}
static int cd(const void*p,const void*q){double u=*(double*)p,v=*(double*)q;return u<v?-1:u>v;}
typedef struct{ll b;double r,m,k;int c,s;}O;
double run(int*id,int m,double*K,int*MX,ll*CT,int nc,double slip,double drop,int sd,int hrs,double cap,double*ddo,int*cnt){double eq=100,pk=100,dd=0;O op[16];int no=0;
 for(int q=0;q<=m;q++){ll t=q<m?a[id[q]]:(ll)9e18; for(;;){int bi=-1;for(int i=0;i<no;i++)if(op[i].b<=t&&(bi<0||op[i].b<op[bi].b))bi=i; if(bi<0)break; eq+=op[bi].m*2*(op[bi].r-slip)/100; if(eq>pk)pk=eq; double d=1-eq/pk; if(d>dd)dd=d; op[bi]=op[--no];}
  if(q==m)break; int i=id[q],s=st[i]; if(dr[sd][i]<=drop)continue; double k=K[s],u=0,um=0,nw=0;int same=0,dup=0; for(int j=0;j<no;j++){u+=op[j].k;um+=op[j].m;if(op[j].c==co[i])dup=1;if(op[j].s==s){same++;}} if(!cal[s]&&hrs){int lo=0,hi=nc;while(lo<hi){int md=(lo+hi)/2;if(CT[md]<=t+hrs*3600000LL)lo=md+1;else hi=md;}int e1=lo;lo=0;hi=nc;while(lo<hi){int md=(lo+hi)/2;if(CT[md]<=t)lo=md+1;else hi=md;}u+=e1-lo;}
  if(dup||same>=MX[s])continue; if(s==isnews&&same*k+k>1+1e-9)continue; if(k==1&&u+k>4+1e-9&&4-u>=.5-1e-9)k=4-u; double mm=(eq-10)/4*k; if(eq-um-10.3<mm)mm=eq-um-10.3; if(mm>cap)mm=cap; if(u+k>4+1e-9||mm<2.5||no>=16)continue; op[no++]=(O){b[i],r[i],mm,k,co[i],s}; if(cnt)cnt[s]++;}
 *ddo=dd; return eq;}
int main(int c,char**v){FILE*f=fopen(v[1],"r");double slip=atof(v[2]),drop=atof(v[3]);int S=atoi(v[4]);double rc=atof(v[5]);int full=atoi(v[6]);fscanf(f,"%d %d %d",&n,&ns,&isnews);for(int i=0;i<ns;i++)fscanf(f,"%d",cal+i);for(int i=0;i<n;i++){fscanf(f,"%d %d %lld %lld %lf %d",st+i,co+i,a+i,b+i,r+i,pe+i);if(r[i]>rc)r[i]=rc;}
 for(int s=0;s<S;s++)for(int i=0;i<n;i++){dr[s][i]=rnd();zz[s][i]=rnd();} double K[MS],PR[MS];int MX[MS];int H=full?2:4; static int id[MT];static ll CT[MT];double*e=malloc(sizeof(double)*S);
 for(;;){int hrs;if(scanf("%d",&hrs)!=1)break;for(int i=0;i<ns;i++)scanf("%lf %d %lf",K+i,MX+i,PR+i); cpr=PR; for(int h=0;h<H;h++){int m0=0,nc=0;static int al[MT];for(int i=0;i<n;i++){int p=full?pe[i]/2:pe[i];if(p==h&&K[st[i]]>0){al[m0++]=i;if(cal[st[i]])CT[nc++]=a[i];}}
   for(int i=1;i<nc;i++){ll t=CT[i];int j=i;while(j&&CT[j-1]>t){CT[j]=CT[j-1];j--;}CT[j]=t;} double sd_=0;int cnt[MS]={0};
   for(int s=0;s<S;s++){memcpy(id,al,m0*sizeof(int));zc=zz[s];qsort(id,m0,sizeof(int),cmpi);double d;e[s]=run(id,m0,K,MX,CT,nc,slip,drop,s,hrs,500,&d,cnt);sd_+=d;} qsort(e,S,sizeof(double),cd); printf("%.2f %.2f %.2f %.3f ",e[S/2],e[S/20],e[0],sd_/S); if(full==2)for(int i=0;i<ns;i++)printf("%.1f ",(double)cnt[i]/S);} printf("\n");fflush(stdout);} return 0;}
