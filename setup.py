from setuptools import setup

setup(
    name='teslatweets',
    version='3.1.0',
    python_requires=">=3.11",
    install_requires=["xdk>=0.9.0", "geopy>=2.4.0", "requests>=2.32.0"],
    packages=['teslatweets'],
    entry_points={
        'console_scripts': [
            'teslatweets=teslatweets:main'
        ],
    }
)
