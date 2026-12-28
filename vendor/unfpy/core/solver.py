"""Equation solvers for unifloc (bisection, ODE)."""

from dataclasses import dataclass

from scipy.integrate import solve_ivp
from scipy.optimize import brentq


@dataclass
class SolveResult:
    """Result of equation solving."""

    x_solution: float = 0.0
    y_solution: float = 0.0
    iterations: int = 0
    found: bool = False
    message: str = ''


def solve_bisection(func, x1, x2, args=(), y_tol=0.001, max_iter=100):
    """
    Solve f(x)=0 using Brent's method (scipy).

    :param func: function f(x, *args) to find root of. Type: callable
    :param x1: left bracket. Type: float
    :param x2: right bracket. Type: float
    :param args: extra arguments for func. Type: tuple
    :param y_tol: tolerance. Type: float
    :param max_iter: max iterations. Type: int
    :return: solve result. Type: SolveResult
    """
    try:
        x_sol = brentq(func, x1, x2, args=args, xtol=y_tol, maxiter=max_iter)
        return SolveResult(
            x_solution=x_sol,
            y_solution=func(x_sol, *args),
            found=True,
        )
    except ValueError as e:
        return SolveResult(found=False, message=str(e))


def solve_ode(func, y0, x_span, args=(), method='RK45', max_step=10.0):
    """
    Solve ODE y'=f(x,y) using scipy.integrate.solve_ivp.

    :param func: right-hand side f(x, y, *args). Type: callable
    :param y0: initial conditions. Type: list[float]
    :param x_span: integration interval (x0, x1). Type: tuple
    :param args: extra arguments. Type: tuple
    :param method: integration method. Type: str
    :param max_step: maximum step size. Type: float
    :return: ODE solution object. Type: OdeSolution
    """
    return solve_ivp(func, x_span, y0, args=args, method=method, max_step=max_step)
