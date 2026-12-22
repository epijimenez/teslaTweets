from setuptools import setup

setup(
    name='teslatweets',
    version='3.0.0',
    python_requires=">=3.9",
    install_requires=["xdk>=0.9.0", "googlemaps>=4.10.0", "requests>=2.32.0"],
    packages=['teslatweets'],
    entry_points={
        'console_scripts': [
            'teslatweets=teslatweets:main'
        ],
    }
)
