// forgot to move the minus sign to the numerator
void Fraction::simplify()
{
    int a = num < 0 ? -num : num, b = den < 0 ? -den : den;
    while (b != 0) { int t = a % b; a = b; b = t; }
    num /= a; den /= a;
}
Fraction Fraction::operator+(const Fraction& o) const
{
    Fraction r(num * o.den + o.num * den, den * o.den);
    return r;
}
Fraction Fraction::operator-(const Fraction& o) const
{
    Fraction r(num * o.den - o.num * den, den * o.den);
    return r;
}
Fraction Fraction::operator*(const Fraction& o) const
{
    return Fraction(num * o.num, den * o.den);
}
bool Fraction::operator==(const Fraction& o) const
{
    return num * o.den == o.num * den;
}
Fraction Fraction::reciprocal() const
{
    return Fraction(den, num);
}
