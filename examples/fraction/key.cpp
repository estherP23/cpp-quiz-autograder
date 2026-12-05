// Answer key for the example quiz. Functions between "// @grade:<id>" and
// "// @end" are replaced by each student's version before compiling.
#include <iostream>
using namespace std;

class Fraction
{
private:
    int num;   // numerator
    int den;   // denominator, always > 0 after simplify()
    void simplify();
public:
    Fraction(int n = 0, int d = 1) : num(n), den(d) { simplify(); }
    Fraction operator+(const Fraction& o) const;
    Fraction operator-(const Fraction& o) const;
    Fraction operator*(const Fraction& o) const;
    bool operator==(const Fraction& o) const;
    Fraction reciprocal() const;
    friend ostream& operator<<(ostream& os, const Fraction& f);
};

ostream& operator<<(ostream& os, const Fraction& f)
{
    os << f.num << "/" << f.den;
    return os;
}

// @grade:simplify
void Fraction::simplify()
{
    if (den < 0) { num = -num; den = -den; }
    int a = num < 0 ? -num : num, b = den;
    while (b != 0) { int t = a % b; a = b; b = t; }
    if (a > 1) { num /= a; den /= a; }
}
// @end

// @grade:add
Fraction Fraction::operator+(const Fraction& o) const
{
    return Fraction(num * o.den + o.num * den, den * o.den);
}
// @end

// @grade:sub
Fraction Fraction::operator-(const Fraction& o) const
{
    return Fraction(num * o.den - o.num * den, den * o.den);
}
// @end

// @grade:mul
Fraction Fraction::operator*(const Fraction& o) const
{
    return Fraction(num * o.num, den * o.den);
}
// @end

// @grade:eq
bool Fraction::operator==(const Fraction& o) const
{
    return num == o.num && den == o.den;
}
// @end

// @grade:recip
Fraction Fraction::reciprocal() const
{
    return Fraction(den, num);
}
// @end

int main()
{
    Fraction a(1, 2), b(1, 3);
    cout << "a = " << a << ", b = " << b << endl;
    cout << "[1] a + b = " << a + b << endl;
    cout << "[2] a - b = " << a - b << endl;
    cout << "[3] a * b = " << a * b << endl;
    cout << "[4] Fraction(2,4) = " << Fraction(2, 4) << endl;
    cout << "[5] Fraction(3,-6) = " << Fraction(3, -6) << endl;
    cout << "[6] a == Fraction(2,4)? " << (a == Fraction(2, 4) ? "yes" : "no") << endl;
    cout << "[7] a == b? " << (a == b ? "yes" : "no") << endl;
    cout << "[8] b.reciprocal() = " << b.reciprocal() << endl;
    return 0;
}
