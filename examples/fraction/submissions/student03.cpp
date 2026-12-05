void Fraction::simplify() {
    if (den < 0) { num = -num; den = -den; }
    for (int g = den; g > 1; g--)
        if (num % g == 0 && den % g == 0) { num /= g; den /= g; break; }
}
// adds numerators and denominators separately (wrong)
Fraction Fraction::operator+(const Fraction& o) const { return Fraction(num + o.num, den + o.den); }
Fraction Fraction::operator-(const Fraction& o) const { return Fraction(num*o.den - o.num*den, den*o.den); }
Fraction Fraction::operator*(const Fraction& o) const { return Fraction(num*o.num, den*o.den); }
bool Fraction::operator==(const Fraction& o) const { return num == o.num && den == o.den; }
// typo: 'numer' does not exist -> compile error only in this function
Fraction Fraction::reciprocal() const { return Fraction(den, numer); }
int main() {
    Fraction a(1, 2), b(1, 3);
    cout << a + b << endl;
}
