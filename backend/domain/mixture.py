import numpy as np
from scipy.optimize import minimize
from scipy.special import digamma, gammaln, logsumexp


def log_weights(matrix, alpha):
    total = alpha.sum()
    return (gammaln(total) - gammaln(total + matrix.sum(axis=1))
            + (gammaln(matrix + alpha) - gammaln(alpha)).sum(axis=1))


def replace_component(matrix, responsibilities, current):
    def loss(log_alpha):
        alpha = np.exp(log_alpha)
        total = alpha.sum()
        derivative = digamma(total) - digamma(total + matrix.sum(axis=1))[:, None]
        derivative = derivative + digamma(matrix + alpha) - digamma(alpha)
        penalty = 0.001 * np.dot(log_alpha, log_alpha)
        return (-float(responsibilities @ log_weights(matrix, alpha)) + penalty,
                -(responsibilities @ derivative) * alpha + 0.002 * log_alpha)

    result = minimize(loss, np.log(current), jac=True, method="L-BFGS-B", bounds=[(-3, 5)] * matrix.shape[1])
    return np.exp(result.x) if result.success else current


def fit(matrix):
    centers = np.asarray([[12.0, 3.0, 4.0], [3.0, 12.0, 4.0]])
    mixing = np.full(2, 0.5)
    prior = -np.inf
    for _ in range(45):
        cells = np.column_stack([log_weights(matrix, center) for center in centers]) + np.log(mixing)
        totals = logsumexp(cells, axis=1)
        evidence = float(totals.sum())
        probability = np.exp(cells - totals[:, None])
        if evidence - prior < 1e-5:
            break
        prior = evidence
        centers = np.asarray([replace_component(matrix, probability[:, j], c) for j, c in enumerate(centers)])
        mixing = probability.mean(axis=0)
    order = np.argsort(-centers[:, 0] / centers.sum(axis=1))
    return centers[order], mixing[order]


def project(known_counts, centers, mixing):
    evidence = np.asarray([log_weights(known_counts[None, :], center)[0] for center in centers]) + np.log(mixing)
    families = np.exp(evidence - logsumexp(evidence))
    updated = centers + known_counts
    proportions = families @ (updated / updated.sum(axis=1, keepdims=True))
    return families, proportions
