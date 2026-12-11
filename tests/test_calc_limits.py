"""
Tests for calc's limits on the size of integers and the length of expressions.

Python computes an integer power or a factorial of any size, in one C call
that holds the GIL until it returns. A few characters such as 9^9^9 used to
stall the whole process for minutes or hours. See `MAX_POWER_BITS` and
`MAX_FACTORIAL_ARGUMENT` in calc.py.

A long chain of integer products builds a huge integer too, one
multiplication at a time. See `MAX_PRODUCT_BITS`.

A long expression takes the parser a long time, whatever it computes. See
`MAX_EXPRESSION_LENGTH`.
"""

import math
import os
import subprocess
import sys
import unittest

from pyparsing import ParseException

import calc
from calc import preview


def evaluate(expr):
    """
    Evaluate `expr` with the default variables and functions.
    """
    return calc.evaluator({}, {}, expr)


class IntegerLimitsTest(unittest.TestCase):
    """
    Integer powers that are too large for a float are refused, and so are
    factorials of more than 1000 and integer products of 2^65536 or more.

    Every expression here is quick to compute even without the limits, so if
    a limit stops working these tests fail instead of hanging. The
    expressions that would hang are in `SlowExpressionsTest`.
    """

    def test_powers_within_the_limit(self):
        """
        Powers that fit in a float give the same results as before
        """
        for expr, expected in [
            ('2^10', 1024),
            ('2^-1', 0.5),
            ('2^1000', 2 ** 1000),
            ('2^1023', 2 ** 1023),
            ('(-2)^1023', -2 ** 1023),
            ('10^308', 10 ** 308),
            ('2^3^2', 512),
            ('(2^3)^2', 64),
            ('2^0.5', 2 ** 0.5),
            ('2.0^3', 8.0),
            ('10^-400', 0.0),
        ]:
            with self.subTest(expr):
                result = evaluate(expr)
                self.assertEqual(result, expected)
                # An integer power is still an exact int, not a float.
                self.assertIs(type(result), type(expected))

    def test_powers_over_the_limit(self):
        """
        An integer power of 2^1024 or more is an OverflowError
        """
        for expr in [
            '2^1024',
            '(-2)^1024',
            '10^342',
            '9^9^5',
            '(9^9)^(9^4)',
            '2^2^2^2^2',
            '2^1000*2^1024',
            'fact(200)^2',
        ]:
            with self.subTest(expr), self.assertRaises(OverflowError):
                evaluate(expr)

    def test_powers_of_function_results(self):
        """
        The limit also applies to integers that a function returned

        `abs` of an integer may give one of numpy's integers. With some
        versions of numpy, a power of one of those and a large Python integer
        is computed as a Python integer.
        """
        self.assertEqual(evaluate('abs(-3)^2'), 9)
        self.assertEqual(evaluate('2^abs(-3)'), 8)
        for expr in ['abs(-2)^1024', '2^abs(-1024)', 'abs(-2)^abs(-1024)']:
            with self.subTest(expr), self.assertRaises(OverflowError):
                evaluate(expr)

    def test_powers_that_cannot_grow(self):
        """
        Powers of -1, 0 and 1 are exact for any exponent
        """
        self.assertEqual(evaluate('1^(10^30)'), 1)
        self.assertEqual(evaluate('(-1)^(10^30)'), 1)
        self.assertEqual(evaluate('(-1)^(10^30+1)'), -1)
        self.assertEqual(evaluate('0^(10^30)'), 0)

    def test_negative_powers_of_zero(self):
        """
        A negative power of zero is still a ZeroDivisionError
        """
        for expr in ['0^-1', '0^-2000']:
            with self.subTest(expr), self.assertRaises(ZeroDivisionError):
                evaluate(expr)

    def test_factorial_within_the_limit(self):
        """
        Factorials of up to 1000 are still exact, and can be divided

        171! and up are too large for a float, but one of them divided by
        another may not be.
        """
        for expr, expected in [
            ('fact(5)', 120),
            ('fact(170)', math.factorial(170)),
            ('fact(171)', math.factorial(171)),
            ('fact(1000)', math.factorial(1000)),
            ('factorial(1000)', math.factorial(1000)),
            ('fact(abs(-5))', 120),
            ('fact(fact(6))', math.factorial(720)),
            ('fact(52)/(fact(5)*fact(47))', 2598960),
            ('fact(200)/fact(198)', 39800),
            ('fact(200)/(fact(3)*fact(197))', 1313400),
            ('fact(1000)/fact(998)', 999000),
        ]:
            with self.subTest(expr):
                self.assertEqual(evaluate(expr), expected)

    def test_factorial_over_the_limit(self):
        """
        A factorial of more than 1000 is a ValueError that says "factorial"

        Capa looks for that word in a ValueError's message to tell the learner
        that the factorial function was the problem.
        """
        for expr in [
            'fact(1001)',
            'factorial(1001)',
            'fact(10000)',
            'fact(abs(-1001))',
            'fact(fact(7))',
        ]:
            with self.subTest(expr), self.assertRaisesRegex(ValueError, 'factorial'):
                evaluate(expr)

    # 64 of the largest powers of two that `^` computes. Their product is
    # 2^65472, which is under the limit for products.
    LARGE_PRODUCT = '*'.join(['2^1023'] * 64)

    def test_products_within_the_limit(self):
        """
        Integer products below 2^65536 give the same results as before
        """
        for label, expr, expected in [
            ('small', '2*3*7', 42),
            ('two large powers', '2^1000*2^1000', 2 ** 2000),
            ('two large factorials', 'fact(1000)*fact(1000)', math.factorial(1000) ** 2),
            ('negative', '(-2)^1023*2^1023', -2 ** 2046),
            ('divided', '2^1000*2^1000/(2^995*2^995)', 1024.0),
            ('7 of the largest factorials', '*'.join(['fact(1000)'] * 7), math.factorial(1000) ** 7),
            ('64 large powers', self.LARGE_PRODUCT, 2 ** 65472),
            ('just under the limit', self.LARGE_PRODUCT + '*2^63', 2 ** 65535),
        ]:
            with self.subTest(label):
                result = evaluate(expr)
                self.assertEqual(result, expected)
                # An integer product is still an exact int, not a float.
                self.assertIs(type(result), type(expected))

    def test_products_over_the_limit(self):
        """
        An integer product of 2^65536 or more is an OverflowError

        That includes a product with one of numpy's integers, which `abs`
        may return.
        """
        for label, expr in [
            ('at the limit', self.LARGE_PRODUCT + '*2^64'),
            ('negative', self.LARGE_PRODUCT + '*(-2)^65'),
            ('function result', self.LARGE_PRODUCT + '*4*abs(-2^62)'),
            ('chain of powers', '*'.join(['9^341'] * 200)),
            ('8 of the largest factorials', '*'.join(['fact(1000)'] * 8)),
            ('long number and large powers', '9' * 4000 + '*' + '*'.join(['2^1023'] * 52)),
        ]:
            with self.subTest(label), self.assertRaisesRegex(OverflowError, 'product'):
                evaluate(expr)

    def test_products_with_zero(self):
        """
        A product with zero is zero, however large the other integer is
        """
        variables = {'huge': 2 ** 70000}
        for expr in ['0*huge', 'huge*0', '0*huge*huge']:
            with self.subTest(expr):
                self.assertEqual(calc.evaluator(variables, {}, expr), 0)

    def test_product_in_parentheses(self):
        """
        A product gives the same result with parentheses around it

        Only a product that is certain to reach 2^65536 is refused, so a few
        that do reach it are computed. Parentheses around one of those don't
        multiply it by anything, so they don't make it an error.
        """
        variables = {'a': 3 * 2 ** 65471, 'b': 3 * 2 ** 62}
        expected = 9 * 2 ** 65533
        self.assertGreater(expected, 2 ** 65536)
        for expr in ['a*b', '(a*b)', '((a*b))', '(a*b)+0']:
            with self.subTest(expr):
                self.assertEqual(calc.evaluator(variables, {}, expr), expected)


class ExpressionLengthTest(unittest.TestCase):
    """
    An expression of more than 5000 characters is refused without being parsed.

    `calc.evaluator` and `calc.preview.latex_preview` use the same parser, so
    the limit applies to both.
    """

    # 2,499 ones and an eleven, which is exactly 5000 characters.
    LONGEST = '+'.join(['1'] * 2499) + '+11'

    def test_longest_expression(self):
        """
        An expression of 5000 characters is evaluated and previewed as before
        """
        self.assertEqual(len(self.LONGEST), 5000)
        self.assertEqual(evaluate(self.LONGEST), 2510)
        self.assertEqual(preview.latex_preview(self.LONGEST), self.LONGEST)

    def test_expression_too_long(self):
        """
        A longer expression is a ParseException, as a syntax error is

        The last one has a syntax error near its start. The error that is
        raised is the one about its length, so it was not parsed.
        """
        for label, expr in [
            ('one character too many', self.LONGEST + '1'),
            ('spaces count', self.LONGEST + ' '),
            ('long sum of factorials', '+'.join(['fact(1000)'] * 1000)),
            ('long and not valid', '1+*' + '1' * 5000),
        ]:
            for function in [evaluate, preview.latex_preview]:
                with self.subTest(label, function=function.__name__):
                    with self.assertRaisesRegex(ParseException, 'longer than 5000 characters'):
                        function(expr)


class DeepNestingTest(unittest.TestCase):
    """
    Deeply nested parentheses are refused quickly.

    calc has no limit of its own for this. The parser calls itself for each
    level of parentheses, and Python's recursion limit stops it after a few
    dozen levels.
    """

    def test_nested_parentheses(self):
        """
        Parentheses nested ten deep are evaluated and previewed
        """
        nested = '(' * 10 + '1' + ')' * 10
        self.assertEqual(evaluate(nested), 1)
        self.assertEqual(preview.latex_preview(nested), nested)

    def test_deeply_nested_parentheses(self):
        """
        Parentheses nested 1000 deep are a RecursionError

        That is far more levels than the recursion limit allows, so the test
        doesn't depend on exactly where the limit falls. Callers treat the
        error as they treat any other invalid input.
        """
        nested = '(' * 1000 + '1' + ')' * 1000
        for function in [evaluate, preview.latex_preview]:
            with self.subTest(function=function.__name__), self.assertRaises(RecursionError):
                function(nested)


class SlowExpressionsTest(unittest.TestCase):
    """
    Expressions that used to take from seconds to forever fail at once.
    """

    # Each of these was a single C call that held the GIL: about six seconds
    # for fact(1000000), about half an hour for 9^9^9, and no end in sight for
    # the others. Nothing in this process could interrupt that, so they are
    # evaluated in another process, which is killed if it takes too long.
    EXPRESSIONS = {
        '9^9^9': 'OverflowError',
        '9^9^9^9': 'OverflowError',
        '(9^9)^(9^9)': 'OverflowError',
        'abs(-9)^(2^64)': 'OverflowError',
        '(10^20)^abs(-10^9)': 'OverflowError',
        'fact(1000000)': 'ValueError',
        'factorial(1000000)': 'ValueError',
        'fact(abs(-1000000))': 'ValueError',
    }
    TIMEOUT_SECONDS = 10

    SCRIPT = (
        "import sys\n"
        "import calc\n"
        "for expr in sys.argv[1:]:\n"
        "    try:\n"
        "        calc.evaluator({}, {}, expr)\n"
        "    except Exception as err:\n"
        "        print(expr, type(err).__name__, flush=True)\n"
        "    else:\n"
        "        print(expr, 'no error', flush=True)\n"
    )

    def test_slow_expressions_fail_fast(self):
        """
        None of the expressions is computed
        """
        # The other process imports calc from the same place as this one.
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
        try:
            output = subprocess.run(
                [sys.executable, '-c', self.SCRIPT, *self.EXPRESSIONS],
                env=env,
                stdout=subprocess.PIPE,
                timeout=self.TIMEOUT_SECONDS,
                check=True,
            ).stdout
        except subprocess.TimeoutExpired as timed_out:
            finished = (timed_out.stdout or b'').decode().splitlines()
            self.fail(
                f"Still evaluating after {self.TIMEOUT_SECONDS} seconds. "
                f"Finished {len(finished)} of {len(self.EXPRESSIONS)} expressions: {finished}"
            )

        expected = [f"{expr} {error}" for expr, error in self.EXPRESSIONS.items()]
        self.assertEqual(output.decode().splitlines(), expected)
