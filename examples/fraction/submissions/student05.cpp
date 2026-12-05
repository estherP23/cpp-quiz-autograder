void Fraction::simplify()
{
    if (den < 0) { num = -num; den = -den; }
    int a = num < 0 ? -num : num, b = den;
    while (b != 0) { int t = a % b; a = b; b = t; }
    if (a > 1) { num /= a; den /= a; }
}
Fraction Fraction::operator+(const Fraction& o) const { return Fraction(num * o.den + o.num * den, den * o.den); }
Fraction Fraction::operator-(const Fraction& o) const { return Fraction(num * o.den - o.num * den, den * o.den); }
Fraction Fraction::operator*(const Fraction& o) const
{
    int* p = nullptr;          // crashes the program
    return Fraction(num * o.num * *p, den * o.den);
}
bool Fraction::operator==(const Fraction& o) const { return num == o.den; }
Fraction Fraction::reciprocal() const { return Fraction(den, num); }
