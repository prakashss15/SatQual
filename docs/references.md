# References

Standard textbooks and software documentation for the methods used. Check editions and page numbers in your library before citing them in the thesis.

## Structural dynamics and vibration

- Rao, S. S. *Mechanical Vibrations*. Pearson. Covers SDOF and MDOF vibration, damping, log decrement, base excitation and transmissibility.
- Thomson, W. T., Dahleh, M. D. *Theory of Vibration with Applications*. Prentice Hall. Covers the Rayleigh method and random vibration.
- Craig, R. R., Kurdila, A. J. *Fundamentals of Structural Dynamics*. Wiley. Covers beam finite elements, modal superposition and effective modal mass.
- Steinberg, D. S. *Vibration Analysis for Electronic Equipment*. Wiley. Covers Miles' equation and 3σ random-vibration responses.
- Wijker, J. J. *Spacecraft Structures*. Springer. Covers spacecraft structural design, quasi-static loads and modal requirements.

## Signal processing

- Welch, P. D. "The use of fast Fourier transform for the estimation of power spectra: a method based on time averaging over short, modified periodograms." *IEEE Transactions on Audio and Electroacoustics*, 15(2), 1967.
- Allemang, R. J. "The modal assurance criterion – twenty years of use and abuse." *Sound and Vibration*, 2003.

## Anomaly detection

- Liu, F. T., Ting, K. M., Zhou, Z.-H. "Isolation Forest." *IEEE International Conference on Data Mining (ICDM)*, 2008.
- Rousseeuw, P. J., Croux, C. "Alternatives to the median absolute deviation." *Journal of the American Statistical Association*, 88(424), 1993.

## Software

NumPy, SciPy (`linalg.eigh`, `signal.welch`, `integrate.solve_ivp`), scikit-learn (`IsolationForest`), Flask, SQLAlchemy, Alembic, SQLite, ReportLab, React, Plotly.js and Three.js. See the official documentation of each project.

## Note on CubeSat requirements

Typical CubeSat values (3U envelope about 100 × 100 × 340 mm, mass of a few kg) are used only as an educational reference. No launch-provider or dispenser requirements document is reproduced. Criterion limits in `configs/qualification_profile.yaml` are illustrative assumptions.
