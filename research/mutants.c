/* Independent C evaluation of five-instruction straight-line double programs.
 * Registers 0,1 hold inputs. Each instruction defines the next register.
 * Bit 5*i + j identifies fault family j at instruction i.
 */
#include <float.h>
#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { SITES = 5, FAMILIES = 5 };
struct op { int left, right; char symbol; };

static uint64_t bits(double x) {
    uint64_t out;
    if (isnan(x)) return UINT64_C(0x7ff8000000000000);
    memcpy(&out, &x, sizeof out);
    return out;
}

static double run(const struct op *code, double x, double y, int fault, unsigned *local) {
    double reg[SITES + 2] = {x, y};
    for (int i = 0; i < SITES; i++) {
        double a = reg[code[i].left], b = reg[code[i].right];
        char op = code[i].symbol;
        double v = op == '+' ? a + b : op == '-' ? a - b : a * b;
        if (fault >= 0 && fault / FAMILIES == i) {
            double original = v;
            switch (fault % FAMILIES) {
                case 0:
                    if (isfinite(v) && fabs(v) > FLT_MAX)
                        v = fabs(v) >= 0x1.ffffffp127 ? copysign(INFINITY,v) : copysign(FLT_MAX,v);
                    else v = (float)v;
                    break;
                case 1: if (v == 0.0) v = 0.0; break;
                case 2: if (fpclassify(v) == FP_SUBNORMAL) v = copysign(0.0, v); break;
                case 3: if (isinf(v)) v = copysign(DBL_MAX, v); break;
                case 4: v = op == '+' ? a - b : a + b; break;
            }
            if (bits(v) != bits(original)) *local |= 1u << fault;
        }
        reg[2 + i] = v;
    }
    return reg[SITES + 1];
}

int main(void) {
    _Static_assert(sizeof(double) == 8 && DBL_MANT_DIG == 53 && FLT_MANT_DIG == 24,
                   "requires binary64 and binary32");
    double xs[256], ys[256];
    int n;
    if (scanf("%d", &n) != 1 || n < 1 || n > 256) return 1;
    for (int k = 0; k < n; k++)
        if (scanf("%la%la", &xs[k], &ys[k]) != 2) return 1;
    while (1) {
        struct op code[SITES];
        for (int i = 0; i < SITES; i++) {
            struct op *p = code + i;
            int got = scanf(" %c%d%d", &p->symbol, &p->left, &p->right);
            if (got == EOF && i == 0) return 0;
            if (got != 3 || !strchr("+-*", p->symbol) || p->left < 0 || p->right < 0 ||
                p->left >= i + 2 || p->right >= i + 2) return 1;
        }
        for (int k = 0; k < n; k++) {
            unsigned local = 0, exposed = 0;
            uint64_t clean = bits(run(code, xs[k], ys[k], -1, &local));
            for (int j = 0; j < SITES * FAMILIES; j++)
                if (bits(run(code, xs[k], ys[k], j, &local)) != clean) exposed |= 1u << j;
            printf("%x %x %016" PRIx64 "\n", local, exposed, clean);
        }
    }
}
