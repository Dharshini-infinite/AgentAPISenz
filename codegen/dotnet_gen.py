"""Generates a layered ASP.NET Core project (Controller -> Service ->
Repository -> Model) for the given spec. Only the repository + Program.cs
wiring differ between the relational and document (MongoDB) families;
Controllers/Services/Dtos are written once and work for both.

Tests run against a fake in-memory repository implementing the same
interface as the real one, so generated tests never require a live
Postgres/MySQL/SQL Server/Mongo instance to run.
"""

import re

from .db_registry import RELATIONAL, get_db_profile
from .field_types import dotnet_field_type

SAMPLE_VALUES = {
    "int": "1", "string": "\"Sample\"", "float": "1.5",
    "bool": "true", "datetime": "DateTime.UtcNow",
}


def _to_prop_name(name: str) -> str:
    parts = re.split(r"[_\-\s]+", name)
    return "".join(p[:1].upper() + p[1:] for p in parts if p)


def _to_pascal(name: str) -> str:
    return (name[:1].upper() + name[1:]) if name else "Item"


def _non_id_fields(spec):
    return [f for f in spec.fields if f.name != "id"]


def _cs_property(field_spec, force_nullable=False) -> str:
    type_info = dotnet_field_type(field_spec.type)
    cs_type = type_info["cs_type"]
    prop_name = _to_prop_name(field_spec.name)
    optional = force_nullable or not field_spec.required

    if cs_type == "string":
        if optional:
            return "    public string? " + prop_name + " { get; set; }"
        return "    public string " + prop_name + " { get; set; } = string.Empty;"
    if optional:
        return "    public " + cs_type + "? " + prop_name + " { get; set; }"
    return "    public " + cs_type + " " + prop_name + " { get; set; }"


def _record_param(field_spec) -> str:
    type_info = dotnet_field_type(field_spec.type)
    cs_type = type_info["cs_type"]
    if not field_spec.required and cs_type != "string":
        cs_type += "?"
    elif not field_spec.required:
        cs_type = "string?"
    return cs_type + " " + _to_prop_name(field_spec.name)


def _sample_args(spec) -> str:
    return ", ".join(SAMPLE_VALUES.get(f.type, "\"Sample\"") for f in _non_id_fields(spec))


def _model_file(spec, profile, project_name) -> str:
    entity = spec.entity_class
    fields = _non_id_fields(spec)
    props = "\n".join(_cs_property(f) for f in fields)

    if profile["family"] == RELATIONAL:
        return (
            "namespace " + project_name + ".Models;\n\n"
            "public class " + entity + "\n"
            "{\n"
            "    public int Id { get; set; }\n"
            + (props + "\n" if props else "") +
            "}\n"
        )

    return (
        "using MongoDB.Bson;\n"
        "using MongoDB.Bson.Serialization.Attributes;\n\n"
        "namespace " + project_name + ".Models;\n\n"
        "public class " + entity + "\n"
        "{\n"
        "    [BsonId]\n"
        "    [BsonRepresentation(BsonType.ObjectId)]\n"
        "    public string Id { get; set; } = string.Empty;\n\n"
        + (props + "\n" if props else "") +
        "}\n"
    )


def _dtos_file(spec, project_name) -> str:
    entity = spec.entity_class
    fields = _non_id_fields(spec)
    create_params = ", ".join(_record_param(f) for f in fields)
    return (
        "namespace " + project_name + ".Dtos;\n\n"
        "public record " + entity + "CreateDto(" + create_params + ");\n\n"
        "public record " + entity + "ResponseDto({id_type} Id" + (", " + create_params if create_params else "") + ");\n"
    )


def _repository_interface(spec, project_name, id_type) -> str:
    entity = spec.entity_class
    return (
        "namespace " + project_name + ".Repositories;\n\n"
        "using " + project_name + ".Models;\n\n"
        "public interface I" + entity + "Repository\n"
        "{\n"
        "    Task<List<" + entity + ">> ListAllAsync();\n"
        "    Task<" + entity + "?> GetByIdAsync(" + id_type + " id);\n"
        "    Task<" + entity + "> CreateAsync(" + entity + " entity);\n"
        "    Task<" + entity + "?> UpdateAsync(" + id_type + " id, Action<" + entity + "> apply);\n"
        "    Task<bool> DeleteAsync(" + id_type + " id);\n"
        "}\n"
    )


def _repository_impl(spec, profile, project_name, entity_plural_class) -> str:
    entity = spec.entity_class

    if profile["family"] == RELATIONAL:
        return (
            "namespace " + project_name + ".Repositories;\n\n"
            "using Microsoft.EntityFrameworkCore;\n\n"
            "using " + project_name + ".Data;\n"
            "using " + project_name + ".Models;\n\n"
            "public class " + entity + "Repository : I" + entity + "Repository\n"
            "{\n"
            "    private readonly AppDbContext _context;\n\n"
            "    public " + entity + "Repository(AppDbContext context)\n"
            "    {\n"
            "        _context = context;\n"
            "    }\n\n"
            "    public async Task<List<" + entity + ">> ListAllAsync() => await _context." + entity_plural_class + ".ToListAsync();\n\n"
            "    public async Task<" + entity + "?> GetByIdAsync(int id) => await _context." + entity_plural_class + ".FindAsync(id);\n\n"
            "    public async Task<" + entity + "> CreateAsync(" + entity + " entity)\n"
            "    {\n"
            "        _context." + entity_plural_class + ".Add(entity);\n"
            "        await _context.SaveChangesAsync();\n"
            "        return entity;\n"
            "    }\n\n"
            "    public async Task<" + entity + "?> UpdateAsync(int id, Action<" + entity + "> apply)\n"
            "    {\n"
            "        var entity = await _context." + entity_plural_class + ".FindAsync(id);\n"
            "        if (entity is null) return null;\n"
            "        apply(entity);\n"
            "        await _context.SaveChangesAsync();\n"
            "        return entity;\n"
            "    }\n\n"
            "    public async Task<bool> DeleteAsync(int id)\n"
            "    {\n"
            "        var entity = await _context." + entity_plural_class + ".FindAsync(id);\n"
            "        if (entity is null) return false;\n"
            "        _context." + entity_plural_class + ".Remove(entity);\n"
            "        await _context.SaveChangesAsync();\n"
            "        return true;\n"
            "    }\n"
            "}\n"
        )

    return (
        "namespace " + project_name + ".Repositories;\n\n"
        "using MongoDB.Driver;\n\n"
        "using " + project_name + ".Models;\n\n"
        "public class " + entity + "Repository : I" + entity + "Repository\n"
        "{\n"
        "    private readonly IMongoCollection<" + entity + "> _collection;\n\n"
        "    public " + entity + "Repository(IMongoDatabase database)\n"
        "    {\n"
        "        _collection = database.GetCollection<" + entity + ">(\"" + spec.entity_plural + "\");\n"
        "    }\n\n"
        "    public async Task<List<" + entity + ">> ListAllAsync() => await _collection.Find(_ => true).ToListAsync();\n\n"
        "    public async Task<" + entity + "?> GetByIdAsync(string id) => await _collection.Find(x => x.Id == id).FirstOrDefaultAsync();\n\n"
        "    public async Task<" + entity + "> CreateAsync(" + entity + " entity)\n"
        "    {\n"
        "        await _collection.InsertOneAsync(entity);\n"
        "        return entity;\n"
        "    }\n\n"
        "    public async Task<" + entity + "?> UpdateAsync(string id, Action<" + entity + "> apply)\n"
        "    {\n"
        "        var entity = await GetByIdAsync(id);\n"
        "        if (entity is null) return null;\n"
        "        apply(entity);\n"
        "        await _collection.ReplaceOneAsync(x => x.Id == id, entity);\n"
        "        return entity;\n"
        "    }\n\n"
        "    public async Task<bool> DeleteAsync(string id)\n"
        "    {\n"
        "        var result = await _collection.DeleteOneAsync(x => x.Id == id);\n"
        "        return result.DeletedCount > 0;\n"
        "    }\n"
        "}\n"
    )


def _service_files(spec, id_type, project_name) -> dict:
    entity = spec.entity_class
    fields = _non_id_fields(spec)
    prop_names = [_to_prop_name(f.name) for f in fields]

    dto_ctor_args = ", ".join(["entity." + p for p in prop_names])
    assign_lines = "\n".join("            entity." + p + " = dto." + p + ";" for p in prop_names)
    create_assign_lines = "\n".join("            " + p + " = dto." + p + "," for p in prop_names)

    interface_cs = (
        "namespace " + project_name + ".Services;\n\n"
        "using " + project_name + ".Dtos;\n\n"
        "public interface I" + entity + "Service\n"
        "{\n"
        "    Task<List<" + entity + "ResponseDto>> ListAllAsync();\n"
        "    Task<" + entity + "ResponseDto?> GetByIdAsync(" + id_type + " id);\n"
        "    Task<" + entity + "ResponseDto> CreateAsync(" + entity + "CreateDto dto);\n"
        "    Task<" + entity + "ResponseDto?> UpdateAsync(" + id_type + " id, " + entity + "CreateDto dto);\n"
        "    Task<bool> DeleteAsync(" + id_type + " id);\n"
        "}\n"
    )

    impl_cs = (
        "namespace " + project_name + ".Services;\n\n"
        "using " + project_name + ".Dtos;\n"
        "using " + project_name + ".Models;\n"
        "using " + project_name + ".Repositories;\n\n"
        "public class " + entity + "Service : I" + entity + "Service\n"
        "{\n"
        "    private readonly I" + entity + "Repository _repository;\n\n"
        "    public " + entity + "Service(I" + entity + "Repository repository)\n"
        "    {\n"
        "        _repository = repository;\n"
        "    }\n\n"
        "    private static " + entity + "ResponseDto ToDto(" + entity + " entity) =>\n"
        "        new " + entity + "ResponseDto(entity.Id" + (", " + dto_ctor_args if dto_ctor_args else "") + ");\n\n"
        "    public async Task<List<" + entity + "ResponseDto>> ListAllAsync()\n"
        "    {\n"
        "        var items = await _repository.ListAllAsync();\n"
        "        return items.Select(ToDto).ToList();\n"
        "    }\n\n"
        "    public async Task<" + entity + "ResponseDto?> GetByIdAsync(" + id_type + " id)\n"
        "    {\n"
        "        var entity = await _repository.GetByIdAsync(id);\n"
        "        return entity is null ? null : ToDto(entity);\n"
        "    }\n\n"
        "    public async Task<" + entity + "ResponseDto> CreateAsync(" + entity + "CreateDto dto)\n"
        "    {\n"
        "        var entity = new " + entity + "\n"
        "        {\n"
        + (create_assign_lines + "\n" if create_assign_lines else "") +
        "        };\n"
        "        var created = await _repository.CreateAsync(entity);\n"
        "        return ToDto(created);\n"
        "    }\n\n"
        "    public async Task<" + entity + "ResponseDto?> UpdateAsync(" + id_type + " id, " + entity + "CreateDto dto)\n"
        "    {\n"
        "        var updated = await _repository.UpdateAsync(id, entity =>\n"
        "        {\n"
        + (assign_lines + "\n" if assign_lines else "") +
        "        });\n"
        "        return updated is null ? null : ToDto(updated);\n"
        "    }\n\n"
        "    public async Task<bool> DeleteAsync(" + id_type + " id) => await _repository.DeleteAsync(id);\n"
        "}\n"
    )

    return {"interface": interface_cs, "impl": impl_cs}


def _controller_file(spec, id_type, project_name) -> str:
    entity = spec.entity_class
    ops = spec.operations
    parts = [
        "namespace " + project_name + ".Controllers;\n\n",
        "using Microsoft.AspNetCore.Mvc;\n\n",
        "using " + project_name + ".Dtos;\n",
        "using " + project_name + ".Services;\n\n",
        "[ApiController]\n",
        "[Route(\"api/" + spec.entity_plural + "\")]\n",
        "public class " + entity + "Controller : ControllerBase\n",
        "{\n",
        "    private readonly I" + entity + "Service _service;\n\n",
        "    public " + entity + "Controller(I" + entity + "Service service)\n",
        "    {\n",
        "        _service = service;\n",
        "    }\n",
    ]

    if "list" in ops:
        parts.append(
            "\n    [HttpGet]\n"
            "    public async Task<ActionResult<IEnumerable<" + entity + "ResponseDto>>> ListAll()\n"
            "    {\n"
            "        return Ok(await _service.ListAllAsync());\n"
            "    }\n"
        )

    if "get_one" in ops:
        parts.append(
            "\n    [HttpGet(\"{id}\")]\n"
            "    public async Task<ActionResult<" + entity + "ResponseDto>> GetById(" + id_type + " id)\n"
            "    {\n"
            "        var item = await _service.GetByIdAsync(id);\n"
            "        if (item is null) return NotFound();\n"
            "        return Ok(item);\n"
            "    }\n"
        )

    if "create" in ops:
        if "get_one" in ops:
            create_return = "return CreatedAtAction(nameof(GetById), new { id = created.Id }, created);"
        else:
            create_return = "return Ok(created);"
        parts.append(
            "\n    [HttpPost]\n"
            "    public async Task<ActionResult<" + entity + "ResponseDto>> Create(" + entity + "CreateDto dto)\n"
            "    {\n"
            "        var created = await _service.CreateAsync(dto);\n"
            "        " + create_return + "\n"
            "    }\n"
        )

    if "update" in ops:
        parts.append(
            "\n    [HttpPut(\"{id}\")]\n"
            "    public async Task<IActionResult> Update(" + id_type + " id, " + entity + "CreateDto dto)\n"
            "    {\n"
            "        var updated = await _service.UpdateAsync(id, dto);\n"
            "        if (updated is null) return NotFound();\n"
            "        return NoContent();\n"
            "    }\n"
        )

    if "delete" in ops:
        parts.append(
            "\n    [HttpDelete(\"{id}\")]\n"
            "    public async Task<IActionResult> Delete(" + id_type + " id)\n"
            "    {\n"
            "        var deleted = await _service.DeleteAsync(id);\n"
            "        if (!deleted) return NotFound();\n"
            "        return NoContent();\n"
            "    }\n"
        )

    parts.append("}\n")
    return "".join(parts)


def _data_context_file(project_name, entity, entity_plural_class) -> str:
    return (
        "using Microsoft.EntityFrameworkCore;\n\n"
        "using " + project_name + ".Models;\n\n"
        "namespace " + project_name + ".Data;\n\n"
        "public class AppDbContext : DbContext\n"
        "{\n"
        "    public AppDbContext(DbContextOptions<AppDbContext> options) : base(options) { }\n\n"
        "    public DbSet<" + entity + "> " + entity_plural_class + " => Set<" + entity + ">();\n"
        "}\n"
    )


def _program_file(profile, project_name, entity, enable_migrations_and_seed) -> str:
    if profile["family"] == RELATIONAL:
        seed_block = (
            "\n// Opt-in only -- never seeds automatically. Set SEED_ON_STARTUP=true in this\n"
            "// deployment's own configuration (a project-level setting, separate from the\n"
            "// codegen tool's ENABLE_MIGRATIONS_AND_SEED) to enable it.\n"
            "if (Environment.GetEnvironmentVariable(\"SEED_ON_STARTUP\") == \"true\")\n"
            "{\n"
            "    using var seedScope = app.Services.CreateScope();\n"
            "    var repository = seedScope.ServiceProvider.GetRequiredService<I" + entity + "Repository>();\n"
            "    await SeedData.SeedAsync(repository);\n"
            "}\n\n"
        ) if enable_migrations_and_seed else "\n"

        return (
            "using Microsoft.EntityFrameworkCore;\n\n"
            "using " + project_name + ".Data;\n"
            "using " + project_name + ".Repositories;\n"
            "using " + project_name + ".Services;\n\n"
            "var builder = WebApplication.CreateBuilder(args);\n\n"
            "builder.Services.AddControllers();\n"
            "builder.Services.AddEndpointsApiExplorer();\n"
            "builder.Services.AddSwaggerGen();\n\n"
            "var connectionString = builder.Configuration.GetConnectionString(\"Default\")\n"
            "    ?? Environment.GetEnvironmentVariable(\"" + profile["env_var"] + "\")\n"
            "    ?? \"" + profile["default_local"] + "\";\n\n"
            "builder.Services.AddDbContext<AppDbContext>(options =>\n"
            "    options." + profile["use_method"] + "(connectionString));\n\n"
            "builder.Services.AddScoped<I" + entity + "Repository, " + entity + "Repository>();\n"
            "builder.Services.AddScoped<I" + entity + "Service, " + entity + "Service>();\n\n"
            "var app = builder.Build();\n\n"
            "// A real EF Core migration (via `dotnet ef migrations add`) requires the .NET\n"
            "// SDK/tooling to compute a model snapshot and can't be hand-generated the way\n"
            "// an Alembic revision can. EnsureCreated() is the baseline needed for this app\n"
            "// to work against a fresh database at all; add real EF migrations yourself once\n"
            "// the schema needs to evolve.\n"
            "using (var schemaScope = app.Services.CreateScope())\n"
            "{\n"
            "    var dbContext = schemaScope.ServiceProvider.GetRequiredService<AppDbContext>();\n"
            "    dbContext.Database.EnsureCreated();\n"
            "}\n"
            + seed_block +
            "if (app.Environment.IsDevelopment())\n"
            "{\n"
            "    app.UseSwagger();\n"
            "    app.UseSwaggerUI();\n"
            "}\n\n"
            "app.UseHttpsRedirection();\n"
            "app.UseAuthorization();\n"
            "app.MapControllers();\n\n"
            "app.Run();\n"
        )

    extras_block = (
        "\nEnsureIndexes.Apply(database);\n\n"
        "// Opt-in only -- never seeds automatically. Set SEED_ON_STARTUP=true in this\n"
        "// deployment's own configuration (a project-level setting, separate from the\n"
        "// codegen tool's ENABLE_MIGRATIONS_AND_SEED) to enable it.\n"
        "if (Environment.GetEnvironmentVariable(\"SEED_ON_STARTUP\") == \"true\")\n"
        "{\n"
        "    using var seedScope = app.Services.CreateScope();\n"
        "    var repository = seedScope.ServiceProvider.GetRequiredService<I" + entity + "Repository>();\n"
        "    await SeedData.SeedAsync(repository);\n"
        "}\n\n"
    ) if enable_migrations_and_seed else "\n"

    data_using = "using " + project_name + ".Data;\n" if enable_migrations_and_seed else ""

    return (
        "using MongoDB.Driver;\n\n"
        + data_using +
        "using " + project_name + ".Repositories;\n"
        "using " + project_name + ".Services;\n\n"
        "var builder = WebApplication.CreateBuilder(args);\n\n"
        "builder.Services.AddControllers();\n"
        "builder.Services.AddEndpointsApiExplorer();\n"
        "builder.Services.AddSwaggerGen();\n\n"
        "var connectionString = Environment.GetEnvironmentVariable(\"" + profile["env_var"] + "\") ?? \"" + profile["default_local"] + "\";\n"
        "var mongoClient = new MongoClient(connectionString);\n"
        "var database = mongoClient.GetDatabase(Environment.GetEnvironmentVariable(\"MONGODB_DATABASE_NAME\") ?? \"app\");\n\n"
        "builder.Services.AddSingleton(database);\n"
        "builder.Services.AddScoped<I" + entity + "Repository, " + entity + "Repository>();\n"
        "builder.Services.AddScoped<I" + entity + "Service, " + entity + "Service>();\n\n"
        "var app = builder.Build();\n"
        + extras_block +
        "if (app.Environment.IsDevelopment())\n"
        "{\n"
        "    app.UseSwagger();\n"
        "    app.UseSwaggerUI();\n"
        "}\n\n"
        "app.UseHttpsRedirection();\n"
        "app.UseAuthorization();\n"
        "app.MapControllers();\n\n"
        "app.Run();\n"
    )


def _seed_sample_object(spec, index: int) -> str:
    assignments = []
    for f in _non_id_fields(spec):
        prop = _to_prop_name(f.name)
        if f.type == "string":
            value = "\"Sample " + str(index) + "\""
        elif f.type == "int":
            value = str(index)
        elif f.type == "float":
            value = str(1.5 * index)
        else:
            value = SAMPLE_VALUES.get(f.type, "\"Sample\"")
        assignments.append(prop + " = " + value)
    return "new " + spec.entity_class + " { " + ", ".join(assignments) + " }"


def _seed_data_file(spec, project_name) -> str:
    entity = spec.entity_class
    samples = ",\n            ".join(_seed_sample_object(spec, i) for i in range(1, 4))
    return (
        "namespace " + project_name + ".Data;\n\n"
        "using " + project_name + ".Models;\n"
        "using " + project_name + ".Repositories;\n\n"
        "public static class SeedData\n"
        "{\n"
        "    public static async Task SeedAsync(I" + entity + "Repository repository)\n"
        "    {\n"
        "        var existing = await repository.ListAllAsync();\n"
        "        if (existing.Count > 0)\n"
        "        {\n"
        "            return;\n"
        "        }\n\n"
        "        var samples = new[]\n"
        "        {\n"
        "            " + samples + "\n"
        "        };\n\n"
        "        foreach (var sample in samples)\n"
        "        {\n"
        "            await repository.CreateAsync(sample);\n"
        "        }\n"
        "    }\n"
        "}\n"
    )


def _ensure_indexes_file(project_name) -> str:
    return (
        "namespace " + project_name + ".Data;\n\n"
        "using MongoDB.Driver;\n\n"
        "// MongoDB is schemaless and already maintains a unique index on _id\n"
        "// automatically -- this is the equivalent of the Alembic migration a\n"
        "// relational backend gets, but there is nothing it needs to do out of the\n"
        "// box. As real query patterns emerge, add indexes here, e.g.:\n"
        "//\n"
        "//   collection.Indexes.CreateOne(new CreateIndexModel<TEntity>(\n"
        "//       Builders<TEntity>.IndexKeys.Ascending(x => x.SomeField)));\n"
        "public static class EnsureIndexes\n"
        "{\n"
        "    public static void Apply(IMongoDatabase database)\n"
        "    {\n"
        "        // No additional indexes are defined yet -- see the comment above.\n"
        "    }\n"
        "}\n"
    )


def _csproj_file(profile, include_tests) -> str:
    package_refs = ["    <PackageReference Include=\"Swashbuckle.AspNetCore\" Version=\"6.6.2\" />"]
    for name, version in profile["nuget"]:
        package_refs.append("    <PackageReference Include=\"" + name + "\" Version=\"" + version + "\" />")

    content = (
        "<Project Sdk=\"Microsoft.NET.Sdk.Web\">\n\n"
        "  <PropertyGroup>\n"
        "    <TargetFramework>net8.0</TargetFramework>\n"
        "    <Nullable>enable</Nullable>\n"
        "    <ImplicitUsings>enable</ImplicitUsings>\n"
        "  </PropertyGroup>\n\n"
        "  <ItemGroup>\n"
        + "\n".join(package_refs) + "\n"
        "  </ItemGroup>\n"
    )

    if include_tests:
        content += (
            "\n  <ItemGroup>\n"
            "    <PackageReference Include=\"Microsoft.NET.Test.Sdk\" Version=\"17.11.1\" />\n"
            "    <PackageReference Include=\"xunit\" Version=\"2.9.0\" />\n"
            "    <PackageReference Include=\"xunit.runner.visualstudio\" Version=\"2.8.2\" />\n"
            "  </ItemGroup>\n"
        )

    content += "\n</Project>\n"
    return content


def _appsettings_file(profile) -> str:
    if profile["family"] != RELATIONAL:
        return (
            "{\n"
            "  \"Logging\": {\n"
            "    \"LogLevel\": {\n"
            "      \"Default\": \"Information\",\n"
            "      \"Microsoft.AspNetCore\": \"Warning\"\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
    return (
        "{\n"
        "  \"ConnectionStrings\": {\n"
        "    \"Default\": \"" + profile["default_local"] + "\"\n"
        "  },\n"
        "  \"Logging\": {\n"
        "    \"LogLevel\": {\n"
        "      \"Default\": \"Information\",\n"
        "      \"Microsoft.AspNetCore\": \"Warning\"\n"
        "    }\n"
        "  }\n"
        "}\n"
    )


def _fake_repository_file(spec, id_type, project_name) -> str:
    entity = spec.entity_class
    id_default = "1" if id_type == "int" else "Guid.NewGuid().ToString()"
    id_assign = "entity.Id = _nextId++;" if id_type == "int" else "entity.Id = " + id_default + ";"
    counter_field = "    private int _nextId = 1;\n" if id_type == "int" else ""

    return (
        "namespace " + project_name + ".Tests;\n\n"
        "using " + project_name + ".Models;\n"
        "using " + project_name + ".Repositories;\n\n"
        "public class Fake" + entity + "Repository : I" + entity + "Repository\n"
        "{\n"
        "    private readonly List<" + entity + "> _items = new();\n"
        + counter_field +
        "\n"
        "    public Task<List<" + entity + ">> ListAllAsync() => Task.FromResult(_items.ToList());\n\n"
        "    public Task<" + entity + "?> GetByIdAsync(" + id_type + " id) => Task.FromResult(_items.FirstOrDefault(x => x.Id == id));\n\n"
        "    public Task<" + entity + "> CreateAsync(" + entity + " entity)\n"
        "    {\n"
        "        " + id_assign + "\n"
        "        _items.Add(entity);\n"
        "        return Task.FromResult(entity);\n"
        "    }\n\n"
        "    public Task<" + entity + "?> UpdateAsync(" + id_type + " id, Action<" + entity + "> apply)\n"
        "    {\n"
        "        var entity = _items.FirstOrDefault(x => x.Id == id);\n"
        "        if (entity is null) return Task.FromResult<" + entity + "?>(null);\n"
        "        apply(entity);\n"
        "        return Task.FromResult<" + entity + "?>(entity);\n"
        "    }\n\n"
        "    public Task<bool> DeleteAsync(" + id_type + " id)\n"
        "    {\n"
        "        var entity = _items.FirstOrDefault(x => x.Id == id);\n"
        "        if (entity is null) return Task.FromResult(false);\n"
        "        _items.Remove(entity);\n"
        "        return Task.FromResult(true);\n"
        "    }\n"
        "}\n"
    )


def _test_file(spec, id_type, project_name) -> str:
    entity = spec.entity_class
    sample_args = _sample_args(spec)
    missing_id = "999" if id_type == "int" else "\"missing\""

    if "create" not in spec.operations:
        return (
            "namespace " + project_name + ".Tests;\n\n"
            "using Xunit;\n\n"
            "public class " + entity + "ServiceTests\n"
            "{\n"
            "    [Fact]\n"
            "    public void NoCreateEndpointRequested()\n"
            "    {\n"
            "        // No create endpoint was requested for this entity; nothing to seed for a CRUD smoke test.\n"
            "        Assert.True(true);\n"
            "    }\n"
            "}\n"
        )

    lines = [
        "namespace " + project_name + ".Tests;\n\n",
        "using Xunit;\n\n",
        "using " + project_name + ".Dtos;\n",
        "using " + project_name + ".Services;\n\n",
        "public class " + entity + "ServiceTests\n",
        "{\n",
        "    [Fact]\n",
        "    public async Task Create_Then_ListAll_ReturnsCreatedItem()\n",
        "    {\n",
        "        var service = new " + entity + "Service(new Fake" + entity + "Repository());\n\n",
        "        var created = await service.CreateAsync(new " + entity + "CreateDto(" + sample_args + "));\n",
        "        var items = await service.ListAllAsync();\n\n",
        "        Assert.Contains(items, i => i.Id == created.Id);\n",
        "    }\n",
    ]

    if "get_one" in spec.operations:
        lines.append(
            "\n    [Fact]\n"
            "    public async Task GetById_ReturnsNull_WhenMissing()\n"
            "    {\n"
            "        var service = new " + entity + "Service(new Fake" + entity + "Repository());\n"
            "        var result = await service.GetByIdAsync(" + missing_id + ");\n"
            "        Assert.Null(result);\n"
            "    }\n"
        )

    lines.append("}\n")
    return "".join(lines)


def _gitignore_file() -> str:
    return (
        "bin/\n"
        "obj/\n"
        "*.user\n"
        "appsettings.Development.json\n"
        "appsettings.Local.json\n"
    )


def _readme(spec, profile, enable_migrations_and_seed: bool) -> str:
    lines = [
        "# " + spec.entity_class + " API\n\n",
        "Generated backend for: " + spec.description + "\n\n",
        "Database: " + spec.database + "\n",
        "Endpoints: " + ", ".join(sorted(spec.operations)) + "\n",
        "\n## Configuration\n\n"
        "Connection strings live in `appsettings.json` (a non-secret local default) and\n"
        "are overridden by the `" + profile.get("env_var", "") + "` environment variable at\n"
        "runtime -- set that as a real Application Setting in Azure/production. For local\n"
        "overrides, ASP.NET Core's convention is `appsettings.Development.json` (already\n"
        "excluded via .gitignore) rather than a `.env` file.\n",
    ]

    if enable_migrations_and_seed:
        if profile["family"] == RELATIONAL:
            lines.append(
                "\n## Schema\n\n"
                "Program.cs calls `dbContext.Database.EnsureCreated()` on startup so the app\n"
                "works against a fresh database. This is not a real EF Core migration -- those\n"
                "require the `dotnet ef` CLI tooling to compute a model snapshot and can't be\n"
                "hand-generated the way an Alembic revision can. Run `dotnet ef migrations add\n"
                "InitialCreate` yourself once the schema needs to evolve.\n\n"
                "## Seed data\n\n"
                "Data/SeedData.cs inserts a few starter rows (skips if the table already has\n"
                "data). Off by default; set `SEED_ON_STARTUP=true` in this project's own\n"
                "configuration to enable it.\n"
            )
        else:
            lines.append(
                "\n## Index setup\n\n"
                "MongoDB is schemaless, so there's no schema migration -- Data/EnsureIndexes.cs\n"
                "is the equivalent hook; add real indexes there as query patterns emerge.\n\n"
                "## Seed data\n\n"
                "Data/SeedData.cs inserts a few starter documents (skips if the collection\n"
                "already has data). Off by default; set `SEED_ON_STARTUP=true` in this\n"
                "project's own configuration to enable it.\n"
            )

    return "".join(lines)


def build_dotnet_files(spec, enable_migrations_and_seed: bool = True) -> list:
    profile = get_db_profile("dotnet", spec.database)
    entity = spec.entity_class
    project_name = entity + "Api"
    entity_plural_class = _to_pascal(spec.entity_plural)
    id_type = "int" if profile["family"] == RELATIONAL else "string"

    dtos_content = _dtos_file(spec, project_name).replace("{id_type}", id_type)
    service_files = _service_files(spec, id_type, project_name)

    files = [
        {"path": project_name + ".csproj", "content": _csproj_file(profile, spec.include_tests)},
        {"path": "README.md", "content": _readme(spec, profile, enable_migrations_and_seed)},
        {"path": ".gitignore", "content": _gitignore_file()},
        {"path": "appsettings.json", "content": _appsettings_file(profile)},
        {"path": "Program.cs", "content": _program_file(profile, project_name, entity, enable_migrations_and_seed)},
        {"path": "Models/" + entity + ".cs", "content": _model_file(spec, profile, project_name)},
        {"path": "Dtos/" + entity + "Dto.cs", "content": dtos_content},
        {"path": "Repositories/I" + entity + "Repository.cs", "content": _repository_interface(spec, project_name, id_type)},
        {"path": "Repositories/" + entity + "Repository.cs", "content": _repository_impl(spec, profile, project_name, entity_plural_class)},
        {"path": "Services/I" + entity + "Service.cs", "content": service_files["interface"]},
        {"path": "Services/" + entity + "Service.cs", "content": service_files["impl"]},
        {"path": "Controllers/" + entity + "Controller.cs", "content": _controller_file(spec, id_type, project_name)},
    ]

    if profile["family"] == RELATIONAL:
        files.append({"path": "Data/AppDbContext.cs", "content": _data_context_file(project_name, entity, entity_plural_class)})

    if enable_migrations_and_seed:
        if profile["family"] != RELATIONAL:
            files.append({"path": "Data/EnsureIndexes.cs", "content": _ensure_indexes_file(project_name)})
        files.append({"path": "Data/SeedData.cs", "content": _seed_data_file(spec, project_name)})

    if spec.include_tests:
        files.append({"path": "Tests/Fake" + entity + "Repository.cs", "content": _fake_repository_file(spec, id_type, project_name)})
        files.append({"path": "Tests/" + entity + "ServiceTests.cs", "content": _test_file(spec, id_type, project_name)})

    return files
