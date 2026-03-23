import numpy as np
def armijo(xk,dk):
  beta=0.5
  sigma=0.2
  m=0
  mmax=20
  mk=0
  while (m <= mmax):
    if (fun(xk+beta**m*dk)<=(fun(xk)+sigma*beta**m*gfun(xk).T *dk)):
      mk = m
      break
    m=m+1
  alpha=beta**mk
  newxk=xk+alpha*dk
  fk=fun(xk)
  newfk = fun(newxk)
  return mk, alpha, newxk, fk, newfk
def fun(x):
  f=100*(x[0,0]**2-x[1,0])**2+(x[0,0]-1)**2
  return f
def gfun(x):
  gf=np.asmatrix([400*x[0,0]*(x[0,0]**2-x[1,0])+2*(x[0,0]-1),
  -200*(x[0,0]**2-x[1,0])]).T
  return gf
xk=np.asmatrix([-1,1]).T; dk=np.asmatrix([1,-2]).T; result=armijo(xk,dk)
print(result)

