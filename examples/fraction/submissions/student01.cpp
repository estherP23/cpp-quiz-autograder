#include <iostream>
using namespace std;
// (class definition and main() omitted — same as the problem)
void Fraction::simplify() {
    if (den < 0) { num = -num; den = -den; }
    int a = abs(num), b = den;
    while (b) { int t = a % b; a = b; b = t; }
    if (a > 1) { num /= a; den /= a; }
}
Fraction Fraction::operator+(const Fraction& o) const { return Fraction(num*o.den + o.num*den, den*o.den); }
Fraction Fraction::operator-(const Fraction& o) const { return Fraction(num*o.den - o.num*den, den*o.den); }
Fraction Fraction::operator*(const Fraction& o) const { return Fraction(num*o.num, den*o.den); }
bool Fraction::operator==(const Fraction& o) const { return num == o.num && den == o.den; }
Fraction Fraction::reciprocal() const { return Fraction(den, num); }
