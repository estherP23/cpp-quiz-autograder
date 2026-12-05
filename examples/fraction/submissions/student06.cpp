#include <iostream>
using namespace std;
class Fraction
{
private:
    int num;
    int den;
    void simplify();
public:
    Fraction(int n = 0, int d = 1) : num(n), den(d) { simplify(); }
    Fraction operator+(const Fraction& o) const;
    Fraction operator-(const Fraction& o) const;
    Fraction operator*(const Fraction& o) const;
    bool operator==(const Fraction& o) const;
    Fraction reciprocal() const;
};
