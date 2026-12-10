import pydantic

from .core import AuthActionConfiguration, ExecutableActionMixin, PullActionConfiguration


class AuthenticateConfig(AuthActionConfiguration, ExecutableActionMixin):
    username: str = pydantic.Field(
        ...,
        title="Username",
        description="Email address of the Blue Ocean Gear account that can see the buoys.",
    )
    password: pydantic.SecretStr = pydantic.Field(
        ...,
        title="Password",
        description="Password of that Blue Ocean Gear account.",
        format="password",
    )
    api_url: str = pydantic.Field(
        "https://buoy.blueoceangear.com/api/v2",
        title="Blue Ocean Gear API URL",
        description="Address of the Blue Ocean Gear API. Change it only if Blue Ocean Gear gives you a new one.",
    )


class PullGearConfiguration(PullActionConfiguration):
    er_site: str = pydantic.Field(
        "https://buoy.pamdas.org",
        title="EarthRanger Buoy site",
        description="EarthRanger site whose gear endpoint receives the buoys.",
    )
    er_token: pydantic.SecretStr = pydantic.Field(
        ...,
        title="EarthRanger API token",
        description=(
            "Token of an EarthRanger user who can create gear for the manufacturer below and see gear "
            "without giving a location, like the rmwHUB connection token."
        ),
        format="password",
    )
    manufacturer_name: str = pydantic.Field(
        "Blue Ocean Gear",
        title="Manufacturer name",
        description="Name of the manufacturer subject group on the EarthRanger site. It must already exist there.",
    )
